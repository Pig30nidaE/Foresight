"""Collect a frozen, month-separated public Chess.com Rapid review cohort.

Run from the repository root with the backend Python environment and --username.
Collect only an account authorized for this review. Use a separate --root for
each account/cohort. Caches contain sanitized game data, not API analysis fields.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import re
import sys
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import chess
import chess.pgn

# Share the collector's bounded retries and Retry-After handling.
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from experiments.player_analysis.data import _atomic, _json_write, _retry_delay

ROOT = Path('.artifacts/game_review/p1-v4')
USERNAME = re.compile(r"[A-Za-z0-9_-]{1,50}\Z")
GAME_URL = re.compile(r'https://www\.chess\.com/game/live/\d+/?\Z')
MONTH = re.compile(r'\d{4}/(0[1-9]|1[0-2])\Z')


def digest(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def candidate(raw: dict, archive: str) -> dict | None:
    if (raw.get('rated') is not True or raw.get('rules') != 'chess'
            or raw.get('time_class') != 'rapid'):
        return None
    url, pgn = raw.get('url'), raw.get('pgn')
    if not isinstance(url, str) or not GAME_URL.fullmatch(url) or not isinstance(pgn, str):
        return None
    white, black = raw.get('white'), raw.get('black')
    if not isinstance(white, dict) or not isinstance(black, dict):
        return None
    if not all(isinstance(side.get('rating'), int) and side['rating'] > 0 for side in (white, black)):
        return None
    if not all(side.get('result') not in (None, 'abandoned') for side in (white, black)):
        return None
    game = chess.pgn.read_game(io.StringIO(pgn))
    if game is None or game.errors or game.headers.get('Result') not in ('1-0', '0-1', '1/2-1/2'):
        return None
    if game.headers.get('SetUp', '0') != '0' or game.headers.get('FEN'):
        return None
    board = chess.Board()
    moves = []
    for move in game.mainline_moves():
        if move not in board.legal_moves:
            return None
        moves.append(move.uci())
        board.push(move)
    if not 30 <= len(moves) <= 160:
        return None
    control = raw.get('time_control')
    if not isinstance(control, str) or not control:
        return None
    clean = chess.pgn.Game()
    clean.headers.clear()
    clean.headers.update({'Event': 'Rated Rapid game', 'Site': url.rstrip('/'),
                          'WhiteElo': str(white['rating']), 'BlackElo': str(black['rating']),
                          'TimeControl': control, 'SourceArchive': archive,
                          'Result': game.headers['Result']})
    node = clean
    for move in moves:
        node = node.add_variation(chess.Move.from_uci(move))
    text = clean.accept(chess.pgn.StringExporter(headers=True, variations=False, comments=False)) + '\n\n'
    return {'url': url.rstrip('/'), 'archive': archive, 'plies': len(moves),
            'white_elo': white['rating'], 'black_elo': black['rating'],
            'source_pgn_sha256': digest(pgn.encode()), 'pgn': text,
            'moves_sha256': digest(' '.join(moves).encode())}


def archive_games(url: str, cache: Path, user_agent: str) -> list[dict]:
    if cache.exists():
        value = json.loads(cache.read_text())
        if (value.get('source') == url and isinstance(value.get('games'), list)
                and value.get('games_sha256') == digest(json.dumps(value['games'], sort_keys=True).encode())):
            return value['games']
        raise ValueError(f'invalid cache: {cache}')
    for attempt in range(1, 4):
        try:
            with urlopen(Request(url, headers={'User-Agent': user_agent, 'Accept': 'application/json'}), timeout=20) as response:
                data = json.load(response)
            if not isinstance(data, dict) or not isinstance(data.get('games'), list):
                raise ValueError(f'invalid archive: {url}')
            games = [game for raw in data['games'] if isinstance(raw, dict)
                     if (game := candidate(raw, url)) is not None]
            value = {'source': url, 'games': games,
                     'games_sha256': digest(json.dumps(games, sort_keys=True).encode())}
            _json_write(cache, value)
            return games
        except HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504) or attempt == 3:
                raise
            delay = _retry_delay(exc.headers.get('Retry-After'), attempt)
            if delay > 30:
                raise RuntimeError(f'retry deferred for {url}: {delay}s') from exc
            time.sleep(delay)
    raise RuntimeError(f'archive fetch failed: {url}')


def stratified(games: list[dict], count: int) -> list[dict]:
    # Deterministic round-robin across coarse length and average-rating bins.
    bins: dict[tuple[int, int], list[dict]] = {}
    for game in sorted(games, key=lambda g: g['url']):
        length = 0 if game['plies'] < 70 else 1 if game['plies'] < 110 else 2
        rating = (game['white_elo'] + game['black_elo']) // 400
        bins.setdefault((length, rating), []).append(game)
    selected = []
    while len(selected) < count and bins:
        for key in sorted(list(bins)):
            selected.append(bins[key].pop(0))
            if not bins[key]:
                del bins[key]
            if len(selected) == count:
                break
    return selected


def write_cohort(root: Path, manifest: dict, sets: dict[str, list[dict]]) -> None:
    manifest['sets'] = {}
    for name, games in sets.items():
        data = ''.join(game['pgn'] for game in games).encode()
        _atomic(root / f'{name}.pgn', data)
        manifest['sets'][name] = {'count': len(games), 'pgn_sha256': digest(data),
                                  'games': [{k: v for k, v in g.items() if k != 'pgn'} for g in games]}
    _json_write(root / 'chesscom-cohort-manifest.json', manifest)


def unused_cohort(root: Path, previous: Path, username: str, user_agent: str,
                  excluded_cohorts: tuple[Path, ...] = ()) -> None:
    # Reuse the original, validated PubAPI cache without looking at any
    # engine result. Exclude all previously selected games, not just the
    # positions that happened to be scored.
    source = previous.read_bytes()
    prior = json.loads(source)
    if prior.get('account') != username or not prior.get('archives'):
        raise ValueError('Use the initial archive cohort for the same account')
    if any(root.resolve() == path.parent.resolve() for path in (previous, *excluded_cohorts)):
        raise ValueError('Use a separate output root for the new cohort')
    manifests = [prior]
    excluded_hashes = []
    for path in excluded_cohorts:
        data = path.read_bytes()
        manifest = json.loads(data)
        if manifest.get('account') != username:
            raise ValueError('Excluded cohorts must belong to the same account')
        manifests.append(manifest)
        excluded_hashes.append(digest(data))
    old = [game for manifest in manifests for cohort in manifest['sets'].values() for game in cohort['games']]
    seen_ids = {game['url'] for game in old}
    seen_moves = {game['moves_sha256'] for game in old}
    prefix = f'https://api.chess.com/pub/player/{username}/games/'
    pool = []
    for entry in prior['archives']:
        url = entry['archive']
        if not url.startswith(prefix) or not MONTH.fullmatch(url[len(prefix):]):
            raise ValueError('Invalid archive in prior cohort')
        cache = previous.parent / 'chesscom-cache' / (url[-7:].replace('/', '-') + '.json')
        if not cache.is_file():
            raise ValueError(f'Missing frozen archive cache: {cache}')
        for game in archive_games(url, cache, user_agent):
            if game['url'] in seen_ids or game['moves_sha256'] in seen_moves:
                continue
            seen_ids.add(game['url'])
            seen_moves.add(game['moves_sha256'])
            pool.append(game)
    evaluation = stratified(pool, 60)
    latency = stratified(evaluation, 8)
    if len(evaluation) != 60 or len(latency) != 8:
        raise ValueError('Insufficient unused Rapid games for a new independent cohort')
    manifest = {'account': username, 'source_manifest_sha256': digest(source),
                'policy': 'Exclude all previously selected URLs and complete UCI sequences; stratify the unused original PubAPI cache by length and Elo.',
                'eligible_unused': len(pool)}
    if excluded_hashes:
        manifest['excluded_manifest_sha256'] = excluded_hashes
    write_cohort(root, manifest, {'eval': evaluation, 'latency-sample': latency})
    print(json.dumps({'eligible_unused': len(pool), 'counts': {'eval': len(evaluation), 'latency-sample': len(latency)}}, sort_keys=True))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, default=ROOT)
    parser.add_argument('--username', required=True)
    parser.add_argument('--user-agent')
    parser.add_argument('--exclude-month', action='append', default=[], metavar='YYYY/MM')
    parser.add_argument('--previous-cohort', type=Path, help='Freeze a new evaluation from unused games in the initial archive cohort cache')
    parser.add_argument('--exclude-cohort', action='append', type=Path, default=[], help='Also exclude a prior evaluation cohort (repeatable)')
    args = parser.parse_args()
    root = args.root
    username = args.username.casefold()
    if not USERNAME.fullmatch(username) or any(not MONTH.fullmatch(month) for month in args.exclude_month):
        raise ValueError('Invalid username or exclusion month')
    user_agent = args.user_agent or f'Foresight review validation (Chess.com username: {username})'
    if args.previous_cohort is not None:
        if args.exclude_month:
            parser.error('--exclude-month applies only to the initial cohort')
        unused_cohort(root, args.previous_cohort, username, user_agent, tuple(args.exclude_cohort))
        return
    if args.exclude_cohort:
        parser.error('--exclude-cohort requires --previous-cohort')
    prefix = f'https://api.chess.com/pub/player/{username}/games/'
    index_path = root / f'{username}-archives.json'
    if not index_path.exists():
        with urlopen(Request(prefix + 'archives', headers={'User-Agent': user_agent, 'Accept': 'application/json'}), timeout=20) as response:
            archive_index = json.load(response)
        if not isinstance(archive_index.get('archives'), list):
            raise ValueError('Invalid archive index')
        _json_write(index_path, archive_index)
    index = json.loads(index_path.read_text())['archives']
    excluded = set(args.exclude_month)
    months = sorted((url for url in index if isinstance(url, str) and url.startswith(prefix)
                     and MONTH.fullmatch(url[len(prefix):]) and url[-7:] not in excluded), reverse=True)
    if len(months) != len(set(months)):
        raise ValueError('duplicate months in archive index')
    pools = {'dev': [], 'eval': []}
    seen_ids, seen_moves = set(), set()
    used = []
    for position, url in enumerate(months):
        # Every fifth newest archive is reserved for development before game selection.
        split = 'dev' if position % 5 == 0 else 'eval'
        cache = root / 'chesscom-cache' / (url[-7:].replace('/', '-') + '.json')
        games = archive_games(url, cache, user_agent)
        used.append({'archive': url, 'split': split, 'eligible_before_dedup': len(games)})
        for game in games:
            if game['url'] in seen_ids or game['moves_sha256'] in seen_moves:
                continue
            seen_ids.add(game['url'])
            seen_moves.add(game['moves_sha256'])
            pools[split].append(game)
        if len(pools['dev']) >= 16 and len(pools['eval']) >= 60:
            break
    dev = stratified(pools['dev'], 16)
    evaluation = stratified(pools['eval'], 60)
    latency = stratified(evaluation, 8)
    manifest = {'account': username, 'excluded_months': sorted(excluded),
                'policy': 'Newest archive first; positions divisible by five are development, others evaluation. Stop at 16/60 eligible or archive exhaustion. Deduplicate URL and full UCI sequence globally in archive order; round-robin length bins (<70, 70-109, 110+) and mean Elo bins of width 200, sorted by URL. Latency uses the same stratification over frozen evaluation games, selected before review results.',
                'archives': used, 'eligible_counts': {k: len(v) for k, v in pools.items()}}
    write_cohort(root, manifest, {'dev': dev, 'eval': evaluation, 'latency-sample': latency})
    print(json.dumps({'eligible': manifest['eligible_counts'], 'counts': {k: v['count'] for k, v in manifest['sets'].items()}, 'archives': len(used)}, sort_keys=True))
    if (len(dev), len(evaluation), len(latency)) != (16, 60, 8):
        raise SystemExit('Insufficient eligible Rapid games for the frozen cohort.')


if __name__ == '__main__':
    main()
