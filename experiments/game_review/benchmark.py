#!/usr/bin/env python3
"""Reproducible local game review benchmark. Run with the backend Python environment.

prepare reads *decompressed bounded prefixes*, not whole archives. run writes private
JSON; neither raw games nor results need to be committed. See --help for options.
"""
from __future__ import annotations

import argparse
import asyncio
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor, as_completed
import hashlib
import importlib.util
import io
import json
import math
from pathlib import Path
import re
import statistics
import shutil
import sys
import time

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend'))
import chess
import chess.engine
import chess.pgn
from app.ml import game_analyzer as candidate
from app.ml import review_engine as review_protocol
from app.ml import review_engine_pool as review_engines
from app.core.config import settings
from app.shared.services import opening_db


def load_baseline(path):
    spec = importlib.util.spec_from_file_location('benchmark_review_baseline', path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module

def version(module):
    value = getattr(module, 'REVIEW_POLICY_VERSION', 'review-v2')
    if value not in tuple(f'review-v{n}' for n in range(2, 18)):
        raise ValueError(f'Unsupported review policy: {value}')
    return value


def modern(module):
    return version(module) != 'review-v2'


def archive_url(game):
    source = game.headers.get('SourceArchive', '')
    if source.startswith(('https://', 'http://')):
        return source
    if re.fullmatch(r"\d{4}-\d{2}\.raw\.pgn", source):
        return 'https://database.lichess.org/standard/lichess_db_standard_rated_' + source[:7] + '.pgn.zst'
    if source.startswith('lichess_db_standard_rated_'):
        return 'https://database.lichess.org/standard/' + source
    return None


def rating_bin(r):
    return 'low' if r < 1400 else 'mid' if r < 1900 else 'high'


def length_bin(n):
    return 'short' if n < 60 else 'medium' if n < 100 else 'long'


def prepare(args):
    # Prefix sampling is deterministic, not representative of the whole archive.
    seen_ids, seen_moves = set(), set()
    pools = defaultdict(list)
    for split, path in [('dev', args.dev_raw), ('eval', args.eval_raw)]:
        with open(path, encoding='utf-8', errors='replace') as f:
            while game := chess.pgn.read_game(f):
                h = game.headers
                event = h.get('Event', '')
                speed = 'Rapid' if event == 'Rated Rapid game' else 'Blitz' if event == 'Rated Blitz game' else None
                if not speed or (split == 'dev' and speed != 'Rapid') or game.errors:
                    continue
                if h.get('Result') not in ('1-0', '0-1', '1/2-1/2') or h.get('Variant', 'Standard') != 'Standard' or h.get('SetUp', '0') != '0':
                    continue
                try:
                    rating = (int(h['WhiteElo']) + int(h['BlackElo'])) // 2
                except (KeyError, ValueError):
                    continue
                moves = list(game.mainline_moves())
                if not 30 <= len(moves) <= 220:
                    continue
                identifier = h.get('Site', '')
                digest = hashlib.sha256(' '.join(m.uci() for m in moves).encode()).hexdigest()
                if not identifier.startswith('https://lichess.org/') or identifier in seen_ids or digest in seen_moves:
                    continue
                seen_ids.add(identifier); seen_moves.add(digest)
                # Rebuild a clean mainline: no annotations, variations, clocks or evals.
                clean = chess.pgn.Game()
                clean.headers.update(h)
                node = clean
                for move in moves:
                    node = node.add_variation(move)
                clean.headers['SourceArchive'] = Path(path).name
                pools[(split, speed, rating_bin(rating), length_bin(len(moves)))].append(clean)
    out = Path(args.output_dir); out.mkdir(parents=True, exist_ok=True)
    counts = {}
    for split, speed, target in [('dev', 'Rapid', 8), ('eval', 'Rapid', 60), ('eval', 'Blitz', 12)]:
        buckets = [pools[(split, speed, r, l)] for r in ('low', 'mid', 'high') for l in ('short', 'medium', 'long')]
        selected = []
        while len(selected) < target and any(buckets):
            for bucket in buckets:
                if bucket and len(selected) < target:
                    selected.append(bucket.pop(0))
        counts[f'{split}_{speed}'] = len(selected)
        mode = 'w' if speed == 'Rapid' else 'a'
        with (out / f'{split}.pgn').open(mode, encoding='utf-8') as f:
            for game in selected:
                print(game, end='\n\n', file=f)
    print(json.dumps(counts, indent=2))
    if counts != {'dev_Rapid': 8, 'eval_Rapid': 60, 'eval_Blitz': 12}:
        raise SystemExit('Insufficient prefix candidates; increase bounded prefix or inspect input.')


def engine(path):
    e = review_protocol.ReviewEngine.popen_uci(path)
    e.configure({'Threads': settings.STOCKFISH_THREADS, 'Hash': settings.STOCKFISH_HASH_MB, 'UCI_ShowWDL': True})
    return e


def load_openings():
    if not opening_db.is_loaded():
        if not opening_db._CACHE_PATH.is_file():
            raise ValueError('Populate the local opening database before running the offline benchmark.')
        asyncio.run(opening_db.load_opening_db())

def exact_iteration(e, board, roots, nodes, depth):
    """Capture only complete exact MultiPV iterations, never the last partial one."""
    iterations = defaultdict(dict)
    with e.analysis(board, chess.engine.Limit(nodes=nodes, depth=depth),
                    multipv=len(roots) if roots else 1, root_moves=roots, game=object()) as stream:
        for info in stream:
            if not all(k in info for k in ('depth', 'score', 'wdl', 'pv')) or not info['pv']:
                continue
            if info.get('lowerbound') or info.get('upperbound'):
                continue
            iterations[info['depth']][info.get('multipv', 1)] = info
    for d in sorted(iterations, reverse=True):
        rows = iterations[d]
        if set(rows) == set(range(1, (len(roots) if roots else 1) + 1)) and (roots is None or {x['pv'][0] for x in rows.values()} == set(roots)):
            return d, rows
    return None, None


def ref(e, board, move, nodes, depth):
    # Separate unrestricted SPV search finds the candidate best. A paired-root
    # MultiPV search compares it with the played move at one exact iteration.
    discovered_depth, best_rows = exact_iteration(e, board, None, nodes, depth)
    if best_rows is None:
        return {'abstention': 'missing_exact_best'}
    root = best_rows[1]['pv'][0]
    if root == move:
        d, a, b = discovered_depth, best_rows[1], best_rows[1]
    else:
        d, rows = exact_iteration(e, board, [root, move], nodes, depth)
        if rows is None:
            return {'abstention': 'no_exact_common_iteration'}
        a = rows[1]
        b = next(line for line in rows.values() if line['pv'][0] == move)
    sa, sb = a['score'].pov(board.turn), b['score'].pov(board.turn)
    wa, wb = a['wdl'].pov(board.turn), b['wdl'].pov(board.turn)
    raw = round(wa.expectation() - wb.expectation(), 4)
    if sa < sb or raw < 0:
        return {'abstention': 'inconsistent_paired_scores', 'depth': d}
    cp = sa.score() - sb.score() if sa.score() is not None and sb.score() is not None else None
    quality = quality_penalty(raw, cp, sa.score(), sb.mate())
    old = 'T2' if sa == sb else tier(raw)
    new = 'T2' if sa == sb or (cp is not None and cp <= 20 and raw <= .01) else tier(quality)
    result = {'depth': d, 'discovery_depth': discovered_depth, 'best': a['pv'][0].uci(),
              'pair_changed_best': a['pv'][0] != root, 'raw_loss': raw, 'quality_loss': quality,
              'cp_loss': cp, 'best_cp': sa.score(), 'best_mate': sa.mate(),
              'played_cp': sb.score(), 'played_mate': sb.mate(),
              'best_wdl': list(wa), 'played_wdl': list(wb), 'v2_tier': old, 'v3_tier': new}
    policy = version(candidate)
    if policy in ('review-v15', 'review-v16', 'review-v17'):
        assessed = candidate._assess_scores(sa, sb, wa.expectation(), wb.expectation())
        if assessed is not None:
            grade = candidate._decision_grade(sa, sb, wa.expectation(), assessed)
            if policy == 'review-v17':
                best_line = candidate._line_from_info(board, a, 1)
                played_line = candidate._line_from_info(board, b, 0)
                if best_line is not None and played_line is not None:
                    grade = candidate._move_grade(board, best_line, played_line, assessed)
            result[f'{policy.removeprefix("review-")}_decision_grade'] = grade.value
    return result


def tier(loss):
    return 'T3' if loss <= .05 else 'T4' if loss <= .10 else 'T5' if loss <= .25 else 'T6'


def quality_penalty(raw, cp, best_cp, played_mate):
    if cp is not None:
        return round(max(raw, min(.25, max(0, cp - 50) / 1500)), 4)
    if best_cp is not None and played_mate is not None and played_mate < 0:
        return round(max(raw, .15), 4)
    return raw


def check_dto(dto):
    errors = []
    board = chess.Board(dto['fen_before'])
    for line in dto['top_moves'] + ([dto['played']] if dto['played'] else []):
        if not line['pv'] or line['pv'][0] != line['uci']:
            errors.append('pv_root')
        b = board.copy()
        for uci in line['pv']:
            m = chess.Move.from_uci(uci)
            if m not in b.legal_moves:
                errors.append('illegal_pv'); break
            b.push(m)
        w = line['wdl']
        if sum(w.values()) != 1000 or any(x < 0 for x in w.values()): errors.append('wdl')
        if abs(line['expected_score'] - (w['wins'] + w['draws'] / 2) / 1000) > 1e-9:
            errors.append('wdl_expectation')
        if (line['cp'] is None) == (line['mate'] is None): errors.append('cp_mate')
    if dto['played'] is not None and dto['played']['uci'] != dto['uci']:
        errors.append('played_root')
    if dto['tier'] is not None:
        if not dto['top_moves'] or dto['played'] is None or dto['top_moves'][0]['rank'] != 1:
            errors.append('missing_graded_lines')
        elif dto['top_moves'][0]['depth'] != dto['played']['depth']:
            errors.append('comparison_depth')
    elif dto['expected_score_loss'] is not None or dto.get('quality_loss') is not None or dto['cp_loss'] is not None:
        errors.append('abstention_loss')
    return errors


def positions(game, mode, index, th):
    moves = list(game.mainline_moves()); board = game.board(); candidates = []
    for i, move in enumerate(moves):
        # Endgame is material-based, not merely a late move number.
        nonpawn = sum(len(board.pieces(p, c)) for p in (chess.KNIGHT, chess.BISHOP, chess.ROOK, chess.QUEEN) for c in chess.COLORS)
        phase = 'endgame' if nonpawn <= 6 else 'early' if i < 40 else 'late'
        candidates.append((i, board.copy(), move, phase))
        board.push(move)
    if mode == 'games': return candidates
    # Preselected deterministic, post-book candidates, alternating colors.
    eligible = [x for x in candidates if x[0] >= max(20, th) and x[1].legal_moves.count() > 1]
    first = [x for x in eligible if x[3] == 'early' and x[0] % 2 == index % 2]
    if not first: first = [x for x in eligible if x[0] % 2 == index % 2] or eligible
    if not first: return []
    a = first[len(first) // 2]
    rest = [x for x in eligible if x[0] != a[0]]
    second = [x for x in rest if x[3] == ('endgame' if index % 2 == 0 else 'late') and x[0] % 2 != a[0] % 2]
    if not second: second = [x for x in rest if x[0] >= 40 and x[0] % 2 != a[0] % 2]
    if not second: second = [x for x in rest if x[0] % 2 != a[0] % 2] or rest
    return [a] + ([second[len(second) // 2]] if second else [])


def isolated_review(mod, eng, board, move, halfmove, book_plies, max_nodes, following_move):
    book = halfmove < book_plies
    policy = version(mod)
    kwargs = {'refinement_max_nodes': max_nodes} if policy != 'review-v2' else {}
    if policy in ('review-v4', 'review-v5', 'review-v6', 'review-v7', 'review-v8', 'review-v9', 'review-v10', 'review-v11', 'review-v12', 'review-v13', 'review-v14', 'review-v15', 'review-v16', 'review-v17'):
        preview = mod._analyze_move(eng, board.copy(), move, halfmove, mod._search_limit(mod.PREVIEW_DEPTH, max_nodes),
                                    book, game_token=object())
        if preview.tier is not None and preview.tier.value in ('TH', 'TF', 'theory', 'forced'):
            return preview.to_dict()
        kwargs['preview'] = preview
        if (policy in ('review-v9', 'review-v10', 'review-v11', 'review-v12', 'review-v13', 'review-v14', 'review-v15', 'review-v16', 'review-v17') and mod._uses_review_neighbors(preview)) or (
                policy in ('review-v7', 'review-v8') and preview.tier is not None
                and preview.tier.value in ('T1', 'T2') and preview.top_moves
                and mod._wdl_saturated(preview.top_moves[0].expected_score)
                and (policy == 'review-v7' or preview.played.rank == 1)):
            limit = mod._search_limit(mod.PREVIEW_DEPTH, max_nodes)
            previous = following = None
            if halfmove:
                before = board.copy()
                previous_move = before.pop()
                previous = mod._analyze_move(eng, before, previous_move, halfmove - 1, limit,
                                             halfmove - 1 < book_plies, game_token=object())
            if following_move is not None:
                after = board.copy()
                after.push(move)
                following = mod._analyze_move(eng, after, following_move, halfmove + 1, limit,
                                              halfmove + 1 < book_plies, game_token=object())
            kwargs['preview_neighbors'] = (previous, following)
    return mod._analyze_move(eng, board.copy(), move, halfmove, mod._search_limit(12, max_nodes),
                             book, game_token=object(), **kwargs).to_dict()


def run_game(payload):
    text, idx, opts = payload
    load_openings()
    game = chess.pgn.read_game(io.StringIO(text)); baseline = load_baseline(opts['baseline'])
    th = candidate._opening_info(game).get('th_plies', 0)
    targets = positions(game, opts['mode'], idx, th)
    game_moves = list(game.mainline_moves())
    output = []; start = time.perf_counter()
    with (engine(opts.get('baseline_engine') or opts['engine']) as eb,
          engine(opts['engine']) as ec,
          engine(opts.get('reference_engine') or opts['engine']) as er):
        for halfmove, board, move, phase in targets:
            following_move = game_moves[halfmove + 1] if halfmove + 1 < len(game_moves) else None
            one = {'halfmove': halfmove, 'phase': phase, 'color': 'white' if board.turn else 'black',
                   'eligible': halfmove >= th and board.legal_moves.count() > 1}
            for name, mod, eng in [('baseline', baseline, eb), ('candidate', candidate, ec)]:
                t = time.perf_counter()
                dto = isolated_review(mod, eng, board, move, halfmove, th, opts['max_nodes'], following_move)
                one[name] = dto
                one[name + '_seconds'] = time.perf_counter() - t
                one[name + '_invariants'] = check_dto(dto)
                if dto['fen_before'] != board.fen() or dto['uci'] != move.uci():
                    one[name + '_invariants'].append('move_state')
                if opts['repeat']:
                    again = isolated_review(mod, eng, board, move, halfmove, th, opts['max_nodes'], following_move)
                    one[name + '_repeat'] = {'grade_equal': dto['tier'] == again['tier'], 'dto_equal': dto == again}
            one['reference'] = ref(er, board, move, opts['reference_nodes'], opts['reference_depth'])
            add_sensitivity(one, er, board, move, idx, opts)
            output.append(one)
    return {'site': game.headers.get('Site'), 'event': game.headers.get('Event'),
            'source_archive': game.headers.get('SourceArchive'),
            'archive_url': archive_url(game),
            'white_elo': game.headers.get('WhiteElo'),
            'black_elo': game.headers.get('BlackElo'), 'time_control': game.headers.get('TimeControl'),
            'total_plies': len(list(game.mainline_moves())), 'evaluated_plies': len(output),
            'elapsed_seconds': time.perf_counter() - start, 'moves': output}


def add_sensitivity(one, er, board, move, idx, opts):
    reference = one['reference']
    severe = (not reference.get('abstention') and
              (one['candidate']['tier'] == 'T6') != (reference['v3_tier'] == 'T6'))
    if opts['sensitivity_nodes'] and (idx % opts['sensitivity_every'] == 0 or severe):
        one['sensitivity'] = ref(er, board, move, opts['sensitivity_nodes'], max(26, opts['reference_depth']))


def mean(xs):
    return statistics.mean(xs) if xs else None


def accuracy(losses):
    floor = math.exp(-4)
    return round(100 * (math.exp(-4 * mean(losses)) - floor) / (1 - floor), 1) if losses else None


def regrade_v3(dto):
    if dto['tier'] in (None, 'TH', 'TF', 'theory', 'forced') or not dto['top_moves'] or not dto['played']:
        return None
    a, b = dto['top_moves'][0], dto['played']
    raw = dto['expected_score_loss']
    if raw is None:
        return None
    cp = dto['cp_loss']
    equal = a['cp'] == b['cp'] and a['mate'] == b['mate']
    quality = quality_penalty(raw, cp, a['cp'], b['mate'])
    return 'T2' if equal or (cp is not None and cp <= 20 and raw <= .01) else tier(quality)


def reference_grade(dto):
    if 'quality_loss' not in dto or dto['tier'] in ('theory', 'forced', 'insight', 'best', 'precise', 'solid', 'slip', 'mistake', 'collapse'):
        return regrade_v3(dto)
    return 'T2' if dto['tier'] == 'T1' else dto['tier']


def summarize(games, elapsed, workers):
    moves = [m for g in games for m in g['moves']]
    decisions = [m for m in moves if m['eligible']]
    comparable = [m for m in decisions if not m['reference'].get('abstention')]
    attempted = [m for m in comparable if 'sensitivity' in m]
    sensitivity = [m for m in attempted if not m['sensitivity'].get('abstention')]
    stable = [m for m in sensitivity if m['reference']['v3_tier'] == m['sensitivity']['v3_tier']]
    result = {'games': len(games), 'positions': len(moves), 'eligible_positions': len(decisions),
              'reference_valid': len(comparable), 'elapsed_wall_seconds': elapsed,
              'outer_workers': workers, 'positions_per_wall_second': len(moves) / elapsed if elapsed else None,
              'gametypes': dict(Counter(g.get('event') for g in games)),
              'timing_note': 'Outer workers are concurrent games; per-move times are serial only with outer workers=1.',
              'phase_counts': dict(Counter(m['phase'] for m in moves)),
              'reference_policy': 'review-v3; named-grade DTOs regraded from scores, T1 normalized to T2',
              'reference_abstentions': dict(Counter(m['reference'].get('abstention') for m in decisions if m['reference'].get('abstention'))),
              'reference_mean_depth': mean([m['reference']['depth'] for m in comparable]),
              'sensitivity_attempted': len(attempted), 'sensitivity_comparisons': len(sensitivity),
              'sensitivity_abstentions': dict(Counter(m['sensitivity'].get('abstention') for m in attempted if m['sensitivity'].get('abstention'))),
              'sensitivity_stable_count': len(stable),
              'sensitivity_v3_agreement': mean([m['reference']['v3_tier'] == m['sensitivity']['v3_tier'] for m in sensitivity])}
    for name in ('baseline', 'candidate'):
        if not any(name in m for m in moves):
            continue
        comparisons, errors, quality_errors, serious = [], [], [], []
        for m in comparable:
            dto, r = m[name], m['reference']
            grade = reference_grade(dto)
            comparisons.append(grade == r['v3_tier'])
            serious.append((grade == 'T6', r['v3_tier'] == 'T6'))
            if dto['expected_score_loss'] is not None:
                errors.append(abs(dto['expected_score_loss'] - r['raw_loss']))
            if dto.get('quality_loss') is not None:
                quality_errors.append(abs(dto['quality_loss'] - r['quality_loss']))
        lines = [line for m in moves for line in m[name]['top_moves'] + ([m[name]['played']] if m[name]['played'] else [])]
        stable_matches = [m for m in stable if reference_grade(m[name]) == m['reference']['v3_tier']]
        result[name] = {'eligible_comparisons': len(comparisons), 'matches': sum(comparisons),
                        'agreement': mean(comparisons), 'stable_reference_comparisons': len(stable),
                        'stable_reference_matches': len(stable_matches),
                        'stable_reference_agreement': len(stable_matches) / len(stable) if stable else None,
                        'serious_tp': sum(a and b for a,b in serious), 'serious_fp': sum(a and not b for a,b in serious),
                        'serious_fn': sum(not a and b for a,b in serious), 'raw_wdl_loss_mae': mean(errors),
                        'quality_loss_mae': mean(quality_errors),
                        'abstentions': dict(Counter(m[name]['uncertainty'] or 'ungraded' for m in decisions if m[name]['tier'] is None)),
                        'mean_depth': mean([line['depth'] for m in decisions for line in m[name]['top_moves'][:1]]),
                        'refinements': sum(bool(m[name].get('refined')) for m in decisions),
                        'pv_lines': len(lines),
                        'invariant_errors': dict(Counter(e for m in moves for e in m[name + '_invariants'])),
                        'grade_repeat_matches': sum(m.get(name + '_repeat', {}).get('grade_equal', False) for m in moves),
                        'dto_repeat_matches': sum(m.get(name + '_repeat', {}).get('dto_equal', False) for m in moves),
                        'repeat_count': sum(name + '_repeat' in m for m in moves),
                        'mean_move_seconds': mean([m[name + '_seconds'] for m in moves if name + '_seconds' in m])}
    policy = version(candidate)
    if policy in ('review-v15', 'review-v16', 'review-v17') and any('candidate' in m for m in moves):
        metric = f'{policy.removeprefix("review-")}_decision_grade'
        pairs = [(m['candidate']['tier'], m['reference'].get(metric)) for m in comparable]
        pairs = [(('best' if actual == 'insight' else actual), expected)
                 for actual, expected in pairs if actual not in (None, 'theory', 'forced') and expected is not None]
        result[f'{metric}_reference'] = {
            'note': 'Deep paired score decision grade; insight normalized to best, separate from v3 metrics.',
            'comparisons': len(pairs), 'matches': sum(actual == expected for actual, expected in pairs),
            'agreement': mean([actual == expected for actual, expected in pairs])}
    return result


def stream_result(result):
    def player(p):
        return {'username': p.username, 'color': p.color, 'total_moves': p.total_moves,
                'tier_counts': p.tier_counts, 'tier_percentages': p.tier_percentages,
                'unclassified_moves': p.unclassified_moves, 'avg_cp_loss': p.avg_cp_loss,
                'accuracy': p.accuracy, 'moves': [m.to_dict() for m in p.analyzed_moves]}
    return {'game_id': result.game_id, 'depth': result.depth, 'opening': result.opening,
            'engine': result.engine, 'nodes_budget': result.nodes_budget,
            'white': player(result.white_analysis), 'black': player(result.black_analysis)}


def validate_stream_result(result, emitted, game, phase, is_v3, mod=None):
    errors = []
    policy = version(mod) if mod is not None else None
    named_grades = policy in ('review-v15', 'review-v16', 'review-v17')
    actual = list(game.mainline_moves())
    board = game.board()
    if len(emitted) != len(actual):
        errors.append(f'{phase}:move_count')
    for i, (dto, move) in enumerate(zip(emitted, actual)):
        before = board.fen()
        color = 'white' if board.turn else 'black'
        legal_count = board.legal_moves.count()
        san, number = board.san(move), board.fullmove_number
        board.push(move)
        if (dto['halfmove'], dto['move_number'], dto['uci'], dto['san'], dto['color'], dto['fen_before'], dto['fen_after']) != (i, number, move.uci(), san, color, before, board.fen()):
            errors.append(f'{phase}:{i}:move_state')
        errors.extend(f'{phase}:{i}:{error}' for error in check_dto(dto))
        tier_value = dto['tier']
        raw = dto['expected_score_loss']
        quality = dto.get('quality_loss') if is_v3 else raw
        valid_tiers = ((None, 'theory', 'forced', 'insight', 'best', 'precise', 'solid', 'slip', 'mistake', 'collapse')
                       if named_grades else (None, 'TH', 'TF', 'T1', 'T2', 'T3', 'T4', 'T5', 'T6'))
        if tier_value not in valid_tiers:
            errors.append(f'{phase}:{i}:tier')
        if tier_value is None:
            if raw is not None or (is_v3 and quality is not None) or not dto['uncertainty']:
                errors.append(f'{phase}:{i}:abstention')
        elif raw is None or quality is None or not (0 <= raw <= 1 and 0 <= quality <= 1):
            errors.append(f'{phase}:{i}:loss_range')
        if tier_value in ('TF', 'forced') and legal_count != 1:
            errors.append(f'{phase}:{i}:forced')
        if named_grades and tier_value not in (None, 'theory', 'forced') and dto['top_moves'] and dto['played']:
            best, played = dto['top_moves'][0], dto['played']
            def score(line):
                return chess.engine.Cp(line['cp']) if line['cp'] is not None else chess.engine.Mate(line['mate'])
            assessed = mod._assess_scores(score(best), score(played), best['expected_score'], played['expected_score'])
            from types import SimpleNamespace

            def evidence(item):
                return SimpleNamespace(rank=item['rank'], score=score(item), expected_score=item['expected_score'],
                                       pv=tuple(chess.Move.from_uci(uci) for uci in item['pv']))

            root = chess.Board(before)
            if assessed is None:
                expected = None
            elif policy == 'review-v17':
                expected = mod._move_grade(root, evidence(best), evidence(played), assessed).value
            else:
                expected = mod._decision_grade(score(best), score(played), best['expected_score'], assessed).value
            if expected != ('best' if tier_value == 'insight' else tier_value):
                errors.append(f'{phase}:{i}:grade')
            if tier_value == 'insight':
                second = dto['top_moves'][1] if len(dto['top_moves']) > 1 else None
                if policy == 'review-v17' and played['rank'] == 2:
                    second = best
                line = evidence(played)
                sacrifice = mod._sacrifice_value(root, line)
                # Alternatives are observable; unrestricted-search provenance is not.
                if policy in ('review-v16', 'review-v17'):
                    exceptional = second is not None and mod._is_insight(root, line, evidence(second), sacrifice)
                else:
                    exceptional = (second is not None and second['rank'] == 2 and best['expected_score'] >= .5
                                   and (second['expected_score'] < .95 or (second['cp'] is not None and second['cp'] < 300))
                                   and sacrifice >= 2)
                if policy != 'review-v17':
                    exceptional = exceptional and played['rank'] == 1 and best['uci'] == played['uci']
                if not exceptional or dto.get('sacrifice_value') != sacrifice:
                    errors.append(f'{phase}:{i}:insight_evidence')
        elif is_v3 and not named_grades and tier_value not in (None, 'TH', 'TF'):
            expected = regrade_v3(dto)
            if expected != ('T2' if tier_value == 'T1' else tier_value):
                errors.append(f'{phase}:{i}:grade')
        if raw is not None and dto['top_moves'] and dto['played']:
            best, played = dto['top_moves'][0], dto['played']
            cp = best['cp'] - played['cp'] if best['cp'] is not None and played['cp'] is not None else None
            if dto['cp_loss'] != cp:
                errors.append(f'{phase}:{i}:cp_loss')
            if abs(raw - round(best['expected_score'] - played['expected_score'], 4)) > 0.00001:
                errors.append(f'{phase}:{i}:raw_loss')
            if is_v3:
                cp = dto['cp_loss']
                if quality != quality_penalty(raw, cp, best['cp'], played['mate']):
                    errors.append(f'{phase}:{i}:quality_loss')
    for color in ('white', 'black'):
        player = result[color]
        selected = [m for m in emitted if m['color'] == color]
        counts = Counter(m['tier'] for m in selected if m['tier'] is not None)
        classified = sum(counts.values())
        losses = [m.get('quality_loss') if is_v3 else m['expected_score_loss'] for m in selected if m['tier'] not in (None, 'TH', 'TF', 'theory', 'forced')]
        losses = [x for x in losses if x is not None]
        expected_accuracy = accuracy(losses)
        cps = [m['cp_loss'] for m in selected if m['cp_loss'] is not None]
        if player['moves'] != selected or player['total_moves'] != len(selected):
            errors.append(f'{phase}:{color}:summary_moves')
        if player['accuracy'] != expected_accuracy or player['avg_cp_loss'] != (round(mean(cps), 1) if cps else None):
            errors.append(f'{phase}:{color}:summary_accuracy')
        if player['unclassified_moves'] != len(selected) - classified:
            errors.append(f'{phase}:{color}:summary_unclassified')
        for tier_name, count in player['tier_counts'].items():
            percentage = round(100 * count / classified, 1) if classified else 0.0
            if count != counts[tier_name] or player['tier_percentages'].get(tier_name) != percentage:
                errors.append(f'{phase}:{color}:summary_tiers')
    return errors


def run_one_stream(mod, game, opts, is_v3, engine_pool=None):
    mod.STOCKFISH_PATH = opts['engine']
    mod.settings.STOCKFISH_REVIEW_MAX_NODES = opts['max_nodes']
    reused_before = engine_pool.reused_count if engine_pool is not None else 0
    kwargs = {'engine_pool': engine_pool} if engine_pool is not None else {}
    started = time.perf_counter()
    state = {'phase': None, 'events': [], 'init': [], 'moves': {'preview': [], 'refining': []},
             'preview': None, 'preview_seconds': None, 'callback_errors': []}

    def on_init(info):
        state['init'].append(info)
        state['events'].append('init')

    def on_phase(phase, depth):
        if phase == 'refining' and (state['preview'] is None or len(state['moves']['preview']) != len(list(game.mainline_moves()))):
            state['callback_errors'].append('refining_before_preview_complete')
        state['phase'] = phase
        state['events'].append(f'{phase}:{depth}')

    def on_move(move):
        if state['phase'] not in state['moves']:
            state['callback_errors'].append('move_outside_phase')
        else:
            state['moves'][state['phase']].append(move)

    def on_preview(result):
        state['events'].append('preview_result')
        state['preview_seconds'] = time.perf_counter() - started
        if state['preview'] is not None or state['phase'] != 'preview':
            state['callback_errors'].append('preview_callback_state')
        if len(state['moves']['preview']) != len(list(game.mainline_moves())):
            state['callback_errors'].append('preview_before_moves_complete')
        state['preview'] = stream_result(result)

    result = mod.analyze_game_streaming(str(game), game_id=game.headers.get('Site', ''),
                                        stockfish_depth=opts['depth'], on_init=on_init,
                                        on_phase=on_phase, on_move=on_move, on_preview=on_preview, **kwargs)
    elapsed = time.perf_counter() - started
    errors = state['callback_errors']
    expected_events = ['init', f'preview:{mod.PREVIEW_DEPTH}', 'preview_result', f"refining:{opts['depth']}"]
    if state['events'] != expected_events:
        errors.append('event_order')
    if len(state['init']) != 1 or state['init'][0]['total_moves'] != len(list(game.mainline_moves())):
        errors.append('init_count')
    final = stream_result(result) if result is not None else None
    if state['preview'] is None or final is None:
        errors.append('missing_result')
    else:
        errors.extend(validate_stream_result(state['preview'], state['moves']['preview'], game, 'preview', is_v3, mod))
        errors.extend(validate_stream_result(final, state['moves']['refining'], game, 'refining', is_v3, mod))
        if state['preview']['depth'] != mod.PREVIEW_DEPTH or final['depth'] != opts['depth']:
            errors.append('result_depth')
        if not (0 < final['nodes_budget'] <= opts['max_nodes']):
            errors.append('nodes_budget')
        if is_v3:
            for preview, final_move in zip(state['moves']['preview'], state['moves']['refining']):
                if preview['tier'] in ('TH', 'TF', 'theory', 'forced') and preview != final_move:
                    errors.append(f"refining:{preview['halfmove']}:fixed_move_changed")
    return {'events': state['events'], 'init': state['init'], 'preview_seconds': state['preview_seconds'],
            'total_seconds': elapsed, 'reused_engines': engine_pool.reused_count - reused_before if engine_pool is not None else 0,
            'preview': state['preview'], 'final': final,
            'preview_moves': state['moves']['preview'], 'final_moves': state['moves']['refining'], 'errors': errors}


def run_stream_game(payload, engine_pool=None):
    text, index, opts = payload
    load_openings()
    game = chess.pgn.read_game(io.StringIO(text))
    output = {'index': index, 'site': game.headers.get('Site'), 'event': game.headers.get('Event'),
              'white_elo': game.headers.get('WhiteElo'), 'black_elo': game.headers.get('BlackElo'),
              'time_control': game.headers.get('TimeControl'), 'source_archive': game.headers.get('SourceArchive'),
              'archive_url': archive_url(game), 'plies': len(list(game.mainline_moves()))}
    modules = [('candidate', candidate)]
    if opts['stream_baseline']:
        modules.append(('baseline', load_baseline(opts['baseline'])))
    for name, mod in modules:
        pool = engine_pool if name == 'candidate' else None
        stream_opts = opts if name == 'candidate' else {**opts, 'engine': opts.get('baseline_engine') or opts['engine']}
        output[name] = run_one_stream(mod, game, stream_opts, modern(mod), pool)
        if opts['repeat']:
            again = run_one_stream(mod, game, stream_opts, modern(mod), pool)
            output[name + '_repeat'] = all(output[name][k] == again[k] for k in ('preview', 'final', 'preview_moves', 'final_moves', 'errors'))
            output[name + '_repeat_moves'] = again['final_moves']
    if opts['stream_reference']:
        th = candidate._opening_info(game).get('th_plies', 0)
        targets = positions(game, 'positions', index, th)
        output['moves'] = []
        with engine(opts.get('reference_engine') or opts['engine']) as er:
            for halfmove, board, move, phase in targets:
                one = {'halfmove': halfmove, 'phase': phase, 'color': 'white' if board.turn else 'black',
                       'eligible': halfmove >= th and board.legal_moves.count() > 1}
                for name, _ in modules:
                    final_moves = output[name]['final_moves']
                    if halfmove >= len(final_moves) or final_moves[halfmove]['halfmove'] != halfmove:
                        raise ValueError(f'{name}: missing final callback DTO for halfmove {halfmove}')
                    dto = final_moves[halfmove]
                    one[name] = dto
                    one[name + '_invariants'] = check_dto(dto)
                    if dto['fen_before'] != board.fen() or dto['uci'] != move.uci():
                        one[name + '_invariants'].append('move_state')
                    if opts['repeat']:
                        repeated = output[name + '_repeat_moves']
                        if halfmove >= len(repeated) or repeated[halfmove]['halfmove'] != halfmove:
                            raise ValueError(f'{name}: missing repeated final callback DTO for halfmove {halfmove}')
                        one[name + '_repeat'] = {'grade_equal': dto['tier'] == repeated[halfmove]['tier'],
                                                 'dto_equal': dto == repeated[halfmove]}
                one['reference'] = ref(er, board, move, opts['reference_nodes'], opts['reference_depth'])
                add_sensitivity(one, er, board, move, index, opts)
                output['moves'].append(one)
    return output


def summarize_stream(games, elapsed, workers, compare_baseline, compare_reference):
    summary = {'games': len(games), 'elapsed_wall_seconds': elapsed, 'outer_workers': workers,
               'gametypes': dict(Counter(g['event'] for g in games)), 'total_game_plies': sum(g['plies'] for g in games),
               'games_per_wall_second': len(games) / elapsed if elapsed else None,
               'timing_note': 'Per-review timing excludes reference and repeat; isolated latency requires outer workers=1. Wall throughput includes all enabled work.'}
    for name in (('candidate', 'baseline') if compare_baseline else ('candidate',)):
        runs = [g[name] for g in games]
        times = sorted(r['total_seconds'] for r in runs)
        phase_moves = [m for r in runs for m in r['preview_moves'] + r['final_moves']]
        summary[name] = {'mean_preview_seconds': mean([r['preview_seconds'] for r in runs if r['preview_seconds'] is not None]),
                         'mean_total_seconds': mean(times), 'median_total_seconds': statistics.median(times) if times else None,
                         'p90_total_seconds': times[math.ceil(.9 * len(times)) - 1] if times else None,
                         'max_total_seconds': max(times) if times else None,
                         'games_at_most_10_seconds': sum(t <= 10 for t in times),
                         'games_at_most_15_seconds': sum(t <= 15 for t in times),
                         'games_with_reused_engines': sum(r.get('reused_engines', 0) > 0 for r in runs),
                         'games_with_errors': sum(bool(r['errors']) for r in runs),
                         'errors': dict(Counter(e.split(':')[-1] for r in runs for e in r['errors'])),
                         'complete_games': sum(r['final'] is not None and len(r['final_moves']) == g['plies'] for g, r in zip(games, runs)),
                         'phase_move_events': len(phase_moves),
                         'pv_lines': sum(len(m['top_moves']) + int(m['played'] is not None) for m in phase_moves),
                         'repeat_count': sum(name + '_repeat' in g for g in games),
                         'repeat_matches': sum(bool(g.get(name + '_repeat')) for g in games),
                         'refinements': sum(bool(m.get('refined')) for r in runs for m in r['final_moves']),
                         'tiers': dict(Counter(m['tier'] or 'unclassified' for r in runs for m in r['final_moves']))}
    if compare_reference:
        summary['reference_comparison'] = summarize(games, None, workers)
    return summary


def file_sha256(path):
    with open(path, 'rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def write_checkpoint(path, data):
    temporary = path.with_suffix('.tmp')
    temporary.write_text(json.dumps(data), encoding='utf-8')
    temporary.replace(path)


def restore_checkpoints(directory, configuration, payload):
    directory.mkdir(parents=True, exist_ok=True)
    manifest = directory / 'configuration.json'
    if manifest.exists():
        if json.loads(manifest.read_text(encoding='utf-8')) != configuration:
            raise ValueError('Checkpoint configuration changed; use a new checkpoint directory.')
    else:
        write_checkpoint(manifest, configuration)
    results = {}
    for _, index, _ in payload:
        path = directory / f'{index:04d}.json'
        if path.exists():
            results[index] = json.loads(path.read_text(encoding='utf-8'))
    return results


def run(args):
    if (args.mode != 'stream' or args.stream_baseline) and not args.baseline:
        raise ValueError('--baseline is required for reference modes and --stream-baseline')
    if (args.stream_baseline or args.stream_reference) and args.mode != 'stream':
        raise ValueError('--stream-baseline and --stream-reference require --mode stream')
    if args.reuse_engines and (args.mode != 'stream' or args.workers != 1 or args.stream_baseline):
        raise ValueError('--reuse-engines requires serial candidate-only stream timing')
    if args.sensitivity_every < 1 or args.workers < 1:
        raise ValueError('--sensitivity-every and --workers must be positive')
    games = []
    with open(args.pgn, encoding='utf-8') as f:
        while game := chess.pgn.read_game(f):
            if game.errors: raise ValueError(f'Invalid PGN: {game.errors}')
            games.append(game)
    if args.max_game_plies:
        games = [g for g in games if sum(1 for _ in g.mainline_moves()) <= args.max_game_plies]
    if args.mode == 'games':
        rapid = [g for g in games if g.headers.get('Event') == 'Rated Rapid game'][:args.rapid_games]
        blitz = [g for g in games if g.headers.get('Event') == 'Rated Blitz game'][:args.blitz_games]
        games = rapid + blitz
    games = games[args.offset:]
    if args.limit: games = games[:args.limit]
    opts = {key: value for key, value in vars(args).items() if key != 'func'}
    opts['stockfish_threads'] = settings.STOCKFISH_THREADS
    opts['stockfish_hash_mb'] = settings.STOCKFISH_HASH_MB
    opts['stockfish_review_workers'] = settings.STOCKFISH_REVIEW_WORKERS
    opts['stockfish_review_idle_seconds'] = settings.STOCKFISH_REVIEW_IDLE_SECONDS
    opts['review_engine_pool_sha256'] = file_sha256(review_engines.__file__)
    opts['review_engine_sha256'] = file_sha256(review_protocol.__file__)
    opts['pgn_sha256'] = file_sha256(args.pgn)
    opts['baseline_version'] = version(load_baseline(args.baseline)) if args.baseline else None
    opts['baseline_sha256'] = file_sha256(args.baseline) if args.baseline else None
    opts['candidate_version'] = version(candidate)
    opts['candidate_sha256'] = file_sha256(candidate.__file__)
    opts['benchmark_sha256'] = file_sha256(__file__)
    opts['engine_sha256'] = file_sha256(shutil.which(args.engine) or args.engine)
    opts['baseline_engine'] = (args.baseline_engine or args.engine) if args.baseline else None
    opts['reference_engine'] = args.reference_engine or args.engine
    opts['baseline_engine_sha256'] = file_sha256(shutil.which(opts['baseline_engine']) or opts['baseline_engine']) if opts['baseline_engine'] else None
    opts['reference_engine_sha256'] = file_sha256(shutil.which(opts['reference_engine']) or opts['reference_engine'])
    if not opening_db._CACHE_PATH.is_file():
        raise ValueError('Populate the local opening database before running the offline benchmark.')
    opts['opening_db_sha256'] = file_sha256(opening_db._CACHE_PATH)
    opts['engine_configuration_note'] = 'Each engine uses configured Threads and Hash; outer workers run games concurrently. Review policies before v4 ignore stockfish_review_workers.'
    payload = [(str(g), i, opts) for i, g in enumerate(games, args.offset)]
    checkpoint = Path(args.checkpoint_dir) if args.checkpoint_dir else None
    results = restore_checkpoints(checkpoint, opts, payload) if checkpoint is not None else {}
    resumed = len(results)
    remaining = [item for item in payload if item[1] not in results]
    started = time.perf_counter()
    worker = run_stream_game if args.mode == 'stream' else run_game

    def record(index, result):
        if checkpoint is not None:
            write_checkpoint(checkpoint / f'{index:04d}.json', result)
        results[index] = result
        count = len(results)
        if args.workers == 1 or count % 8 == 0 or count == len(payload):
            print(f'Completed {count}/{len(payload)} games', file=sys.stderr, flush=True)

    if resumed:
        print(f'Restored {resumed}/{len(payload)} games', file=sys.stderr, flush=True)
    if args.workers == 1:
        engine_pool = review_engines.ReviewEnginePool(settings.STOCKFISH_REVIEW_IDLE_SECONDS) if args.reuse_engines else None
        try:
            for item in remaining:
                result = run_stream_game(item, engine_pool) if engine_pool is not None else worker(item)
                record(item[1], result)
        finally:
            if engine_pool is not None:
                engine_pool.close()
    elif remaining:
        with ProcessPoolExecutor(max_workers=args.workers) as pool:
            futures = {pool.submit(worker, item): item[1] for item in remaining}
            for future in as_completed(futures):
                record(futures[future], future.result())
    elapsed = time.perf_counter() - started
    ordered = [results[index] for _, index, _ in payload]
    # A resumed run has no single continuous wall-clock throughput measurement.
    wall = None if resumed else elapsed
    summary = summarize_stream(ordered, wall, args.workers, args.stream_baseline, args.stream_reference) if args.mode == 'stream' else summarize(ordered, wall, args.workers)
    summary['resumed_games'] = resumed
    summary['current_run_wall_seconds'] = elapsed
    output = {'configuration': opts, 'summary': summary, 'games': ordered}
    write_checkpoint(Path(args.output), output)
    print(json.dumps(summary, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    subs = parser.add_subparsers(dest='command', required=True)
    prep = subs.add_parser('prepare', help='Select stratified clean games from two monthly prefix PGNs')
    prep.add_argument('--dev-raw', required=True); prep.add_argument('--eval-raw', required=True)
    prep.add_argument('--output-dir', required=True); prep.set_defaults(func=prepare)
    p = subs.add_parser('run', help='Compare baseline and candidate against an independent v3-policy paired-root reference')
    p.add_argument('--pgn', required=True); p.add_argument('--baseline'); p.add_argument('--output', required=True)
    p.add_argument('--engine', default=candidate.STOCKFISH_PATH); p.add_argument('--mode', choices=('positions', 'games', 'stream'), default='positions')
    p.add_argument('--baseline-engine', help='Independent executable for the baseline (defaults to --engine)')
    p.add_argument('--reference-engine', help='Independent reference executable, e.g. unmodified SF18 (defaults to --engine)')
    p.add_argument('--limit', type=int, default=0); p.add_argument('--offset', type=int, default=0); p.add_argument('--workers', type=int, default=1, help='Concurrent outer games; use 1 for isolated latency')
    p.add_argument('--checkpoint-dir', help='Save each completed game; resume using the same inputs, settings and directory')
    p.add_argument('--max-game-plies', type=int, default=0, help='Limit complete-game lengths before selecting the sample')
    p.add_argument('--stream-baseline', action='store_true', help='Also run the complete baseline stream; requires --baseline')
    p.add_argument('--stream-reference', action='store_true', help='Compare predetermined postbook final callback DTOs to the independent reference')
    p.add_argument('--reuse-engines', action='store_true', help='Reuse idle engine processes across serial uncached candidate reviews')
    p.add_argument('--depth', type=int, choices=candidate.REVIEW_DEPTHS, default=12, help='Streaming target depth')
    p.add_argument('--rapid-games', type=int, default=12); p.add_argument('--blitz-games', type=int, default=2)
    p.add_argument('--max-nodes', type=int, default=settings.STOCKFISH_REVIEW_MAX_NODES)
    p.add_argument('--reference-nodes', type=int, default=1200000); p.add_argument('--reference-depth', type=int, default=22)
    p.add_argument('--sensitivity-nodes', type=int, default=0); p.add_argument('--repeat', action='store_true')
    p.add_argument('--sensitivity-every', type=int, default=1, help='Recheck every Nth game and candidate severe disagreements when sensitivity is enabled')
    p.set_defaults(func=run)
    args = parser.parse_args(); args.func(args)


if __name__ == '__main__': main()
