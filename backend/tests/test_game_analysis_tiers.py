import shutil
from dataclasses import replace

import chess
import chess.engine
import pytest

from app.ml.game_analyzer import (
    MoveTier, PlayerAnalysisResult, STOCKFISH_PATH, _analyze_move, _assess_scores, _compute_accuracy, _determine_tier,
)
from app.ml.review_engine import ReviewEngine


class EngineResponses:
    def __init__(self, *batches):
        self.batches = iter(batches)
        self.roots = []
        self.tokens = []

    def collect_pv_infos(self, board, limit, *, multipv, game, root_moves, on_info):
        self.roots.append((board.fen(), root_moves, limit.depth, multipv, limit.nodes))
        self.tokens.append(game)
        for entry in next(self.batches):
            if on_info(entry):
                break


def info(uci, score, depth=12, color=chess.WHITE, rank=1, wdl=None, **flags):
    return {"pv": [chess.Move.from_uci(uci)], "score": chess.engine.PovScore(score, color),
            "depth": depth, "multipv": rank, "wdl": chess.engine.PovWdl(wdl or score.wdl(), color), **flags}


@pytest.mark.parametrize(("loss", "best", "tier"), [
    (0, True, MoveTier.T2), (0, False, MoveTier.T3),
    (0.05, False, MoveTier.T3), (0.0501, False, MoveTier.T4),
    (0.10, False, MoveTier.T4), (0.1001, False, MoveTier.T5),
    (0.25, False, MoveTier.T5), (0.2501, False, MoveTier.T6),
])
def test_grade_boundaries(loss, best, tier):
    assert _determine_tier(loss, best) == tier


def test_actual_move_outside_candidates_compared_at_same_root():
    board = chess.Board()
    root = board.fen()
    engine = EngineResponses([
        info("e2e4", chess.engine.Cp(100)),
        info("d2d4", chess.engine.Cp(70), rank=2),
    ], [info("a2a3", chess.engine.Cp(-50))])
    move = _analyze_move(engine, board, chess.Move.from_uci("a2a3"), 0, chess.engine.Limit(depth=12), False)

    assert engine.roots == [(root, None, 12, 2, None), (root, [chess.Move.from_uci("a2a3")], 12, 1, None)]
    assert move.fen_before == root and move.fen_after == board.fen()
    assert move.played.uci == "a2a3" and move.played.rank == 0
    assert move.cp_loss == 150
    assert move.expected_score_loss > 0
    assert move.quality_loss >= move.expected_score_loss
    assert move.to_dict()["top_moves"][0]["pv"] == ["e2e4"]
    assert len(board.move_stack) == 1


@pytest.mark.parametrize("forced", [
    info("a2a3", chess.engine.Cp(200)),
    info("a2a3", chess.engine.Cp(0), depth=11),
    info("a2a3", chess.engine.Cp(0), upperbound=True),
])
def test_inconsistent_or_bounded_search_is_not_zero_loss(forced):
    board = chess.Board()
    engine = EngineResponses([info("e2e4", chess.engine.Cp(30)),
                              info("d2d4", chess.engine.Cp(20), rank=2)], [forced], [])
    move = _analyze_move(engine, board, chess.Move.from_uci("a2a3"), 0, chess.engine.Limit(depth=12), False)
    assert move.tier is None
    assert move.expected_score_loss is None and move.quality_loss is None and move.cp_loss is None
    summary = PlayerAnalysisResult("White", "white", [move])
    assert summary.unclassified_moves == 1
    assert summary.accuracy is None and summary.avg_cp_loss is None
    assert sum(summary.tier_counts.values()) == 0


def test_partial_multipv_iteration_uses_last_completed_round_without_retry():
    engine = EngineResponses([
        info("d2d4", chess.engine.Cp(70), depth=11),
        info("a2a3", chess.engine.Cp(-100), depth=11, rank=2),
        info("e2e4", chess.engine.Cp(80), lowerbound=True),
        info("a2a3", chess.engine.Cp(-120), depth=11, rank=2),
    ])
    board = chess.Board()
    move = _analyze_move(engine, board, chess.Move.from_uci("a2a3"), 0,
                         chess.engine.Limit(depth=12, nodes=120_000), False)
    assert move.uncertainty is None and move.tier is not None
    assert move.top_moves[0].uci == "d2d4"
    assert move.top_moves[0].depth == move.played.depth == 11
    assert move.cp_loss == 170 and move.expected_score_loss > 0
    assert len(board.move_stack) == 1 and len(engine.roots) == 1


def test_forced_move_uses_deepest_shared_exact_iteration():
    engine = EngineResponses([
        info("e2e4", chess.engine.Cp(50), depth=10),
        info("d2d4", chess.engine.Cp(30), depth=10, rank=2),
        info("e2e4", chess.engine.Cp(80), depth=11),
        info("d2d4", chess.engine.Cp(60), depth=11, rank=2),
    ], [
        info("a2a3", chess.engine.Cp(-50), depth=10),
        info("a2a3", chess.engine.Cp(-100), depth=11, upperbound=True),
    ])
    move = _analyze_move(engine, chess.Board(), chess.Move.from_uci("a2a3"), 0,
                         chess.engine.Limit(depth=12, nodes=120_000), False)
    assert move.played.depth == move.top_moves[0].depth == 10
    assert move.cp_loss == 100 and move.tier is not None


def test_joint_comparison_repairs_contradictory_forced_score():
    engine = EngineResponses([
        info("e2e4", chess.engine.Cp(30)),
        info("d2d4", chess.engine.Cp(20), rank=2),
    ], [info("a2a3", chess.engine.Cp(50))], [
        info("a2a3", chess.engine.Cp(200), wdl=chess.engine.Wdl(1000, 0, 0)),
        info("e2e4", chess.engine.Cp(30), rank=2, wdl=chess.engine.Wdl(0, 1000, 0)),
    ])
    move = _analyze_move(engine, chess.Board(), chess.Move.from_uci("a2a3"), 0,
                         chess.engine.Limit(depth=12), False)
    assert move.tier == MoveTier.T2 and move.quality_loss == 0
    assert move.played == move.top_moves[0] and move.top_moves[0].uci == "a2a3"
    assert not move.is_only_best  # a restricted pair cannot establish a unique good move


def preview_for(move, best_cp, played_cp, best_wdl=None, played_wdl=None):
    board = chess.Board()
    second = "d2d4" if move == "e2e4" else move
    candidates = [info("e2e4", chess.engine.Cp(best_cp), depth=8, wdl=best_wdl),
                  info(second, chess.engine.Cp(played_cp), depth=8, rank=2, wdl=played_wdl),
                  info("g1f3", chess.engine.Cp(played_cp - 10), depth=8, rank=3)]
    return _analyze_move(EngineResponses(candidates), board, chess.Move.from_uci(move), 0,
                         chess.engine.Limit(depth=8, nodes=20_000), False)


def preview_outside_candidates(move, best_cp, played_cp, best_wdl, played_wdl):
    candidates = [info(uci, chess.engine.Cp(best_cp - 5 * (rank - 1)),
                       depth=8, rank=rank, wdl=best_wdl)
                  for rank, uci in enumerate(("e2e4", "d2d4", "g1f3"), 1)]
    forced = [info(move, chess.engine.Cp(played_cp), depth=8, wdl=played_wdl)]
    return _analyze_move(EngineResponses(candidates, forced), chess.Board(), chess.Move.from_uci(move), 0,
                         chess.engine.Limit(depth=8, nodes=20_000), False)


def final_review(engine, move, preview):
    return _analyze_move(engine, chess.Board(), chess.Move.from_uci(move), 0,
                         chess.engine.Limit(depth=12, nodes=100_000), False,
                         refinement_max_nodes=2_000_000, preview=preview)


def test_agreeing_near_best_requires_deep_consistent_current_root():
    preview = preview_for("e2e4", 30, 20)
    engine = EngineResponses([info("e2e4", chess.engine.Cp(35), depth=d) for d in range(11, 19)])
    move = final_review(engine, "e2e4", preview)
    assert move.tier == MoveTier.T2 and move.refined
    assert move.played.depth == 16 and move.expected_score_loss == 0


def test_preview_near_tie_can_be_confirmed_by_global_discovery():
    draw = chess.engine.Wdl(0, 1000, 0)
    preview = preview_for("d2d4", 30, 25, draw, draw)
    assert preview.tier == MoveTier.T2 and preview.played.rank == 2
    engine = EngineResponses([info("d2d4", chess.engine.Cp(30), depth=d, wdl=draw) for d in (19, 20)])
    move = final_review(engine, "d2d4", preview)
    assert move.tier == MoveTier.T2 and move.played.rank == 1 and move.refined
    assert move.played.depth == 20


def test_independent_pair_does_not_inherit_even_naturally_completed_discovery():
    draw = chess.engine.Wdl(0, 1000, 0)
    preview = preview_for("d2d4", 30, 25, draw, draw)
    discovery = [info("e2e4", chess.engine.Cp(30), depth=d, wdl=draw) for d in (20, 21)]
    pair = [line for d in (19, 20) for line in (
        info("e2e4", chess.engine.Cp(30), depth=d, wdl=draw),
        info("d2d4", chess.engine.Cp(25), depth=d, rank=2, wdl=draw),
    )]
    engine = EngineResponses(discovery, pair)
    move = final_review(engine, "d2d4", preview)
    assert move.tier == MoveTier.T2 and move.played.depth == 20
    assert engine.tokens[0] is not engine.tokens[1]
    assert all(search[4] == 1_200_000 for search in engine.roots)


def test_early_stopped_discovery_does_not_seed_the_following_pair():
    draw = chess.engine.Wdl(0, 1000, 0)
    preview = preview_for("d2d4", 30, 25, draw, draw)
    discovery = [info("e2e4", chess.engine.Cp(30), depth=d, wdl=draw) for d in (17, 18)]
    pair = [line for d in (17, 18) for line in (
        info("e2e4", chess.engine.Cp(30), depth=d, wdl=draw),
        info("d2d4", chess.engine.Cp(25), depth=d, rank=2, wdl=draw),
    )]
    engine = EngineResponses(discovery, pair)
    move = _analyze_move(engine, chess.Board(), chess.Move.from_uci("d2d4"), 0,
                         chess.engine.Limit(depth=18, nodes=600_000), False,
                         refinement_max_nodes=2_000_000, preview=preview)
    assert move.tier == MoveTier.T2 and move.played.depth == 18
    assert engine.tokens[0] is not engine.tokens[1]


def test_decisive_near_tie_cannot_hide_a_better_global_move():
    won = chess.engine.Wdl(1000, 0, 0)
    preview = preview_for("d2d4", 600, 595, won, won)
    assert preview.tier == MoveTier.T2
    discovery = [info("g1f3", chess.engine.Cp(700), depth=d, wdl=won) for d in (14, 15, 16)]
    paired = [line for d in (14, 15, 16) for line in (
        info("g1f3", chess.engine.Cp(700), depth=d, wdl=won),
        info("d2d4", chess.engine.Cp(640), depth=d, rank=2, wdl=won),
    )]
    engine = EngineResponses(discovery, paired)
    move = final_review(engine, "d2d4", preview)
    assert move.tier == MoveTier.T3 and move.cp_loss == 60 and move.refined
    assert move.top_moves[0].uci == "g1f3" and move.played.depth == 16
    assert all(search[4] == 1_200_000 for search in engine.roots)


def test_shortened_alternative_discovery_cannot_finalize_a_saturated_near_tie():
    won = chess.engine.Wdl(1000, 0, 0)
    preview = preview_for("d2d4", 600, 595, won, won)
    discovery = [info("e2e4", chess.engine.Cp(605), depth=d, wdl=won) for d in range(15, 19)]
    paired = [line for d in range(17, 21) for line in (
        info("e2e4", chess.engine.Cp(605), depth=d, wdl=won),
        info("d2d4", chess.engine.Cp(595), depth=d, rank=2, wdl=won),
    )]
    rediscovered = [info("g1f3", chess.engine.Cp(700), depth=21, wdl=won)]
    checked = [
        info("g1f3", chess.engine.Cp(700), depth=20, wdl=won),
        info("d2d4", chess.engine.Cp(640), depth=20, rank=2, wdl=won),
    ]
    engine = EngineResponses(discovery, paired, rediscovered, checked)
    move = final_review(engine, "d2d4", preview)
    assert move.tier == MoveTier.T3 and move.cp_loss == 60
    assert move.top_moves[0].uci == "g1f3" and move.played.depth == 20
    assert len(set(engine.tokens)) == 4


def test_wide_saturated_best_can_finish_at_confirmed_current_root():
    won = chess.engine.Wdl(1000, 0, 0)
    preview = preview_for("e2e4", 600, 500, won, won)
    engine = EngineResponses([info("e2e4", chess.engine.Cp(620 + d), depth=d, wdl=won)
                              for d in range(11, 17)])
    move = final_review(engine, "e2e4", preview)
    assert move.tier == MoveTier.T2 and move.refined
    assert move.played.depth == 13 and move.played.score.score() == 633
    assert move.expected_score_loss == 0 and move.top_moves[0] == move.played


@pytest.mark.parametrize(("corroborates", "preview_rank"), [(True, 1), (False, 1), (True, 2)])
def test_saturated_narrow_best_requires_preview_rank_and_current_root_corroboration(corroborates, preview_rank):
    won, lost = chess.engine.Wdl(1000, 0, 0), chess.engine.Wdl(0, 0, 1000)
    before = chess.Board()
    before.push_san("Nf3")
    previous_move = before.parse_san("d5")
    move = chess.Move.from_uci("e2e4")
    preview_limit = chess.engine.Limit(depth=8, nodes=20_000)
    previous = _analyze_move(EngineResponses([
        info("d7d5", chess.engine.Cp(-600), 8, chess.BLACK, wdl=lost, pv=[previous_move, move]),
        info("e7e5", chess.engine.Cp(-610), 8, chess.BLACK, rank=2, wdl=lost),
        info("g8f6", chess.engine.Cp(-620), 8, chess.BLACK, rank=3, wdl=lost),
    ]), before, previous_move, 1, preview_limit, False)
    board = before
    best, second = ("e2e4", "d2d4") if preview_rank == 1 else ("d2d4", "e2e4")
    preview = _analyze_move(EngineResponses([
        info(best, chess.engine.Cp(600 if preview_rank == 1 else 605), 8, wdl=won),
        info(second, chess.engine.Cp(570 if preview_rank == 1 else 600), 8, rank=2, wdl=won),
        info("b1c3", chess.engine.Cp(550), 8, rank=3, wdl=won),
    ]), board.copy(), move, 2, preview_limit, False)
    after = board.copy()
    after.push(move)
    child_cp = -600 if corroborates else -450
    following = _analyze_move(EngineResponses([
        info("d5e4", chess.engine.Cp(child_cp), 8, chess.BLACK, wdl=lost),
        info("c7c6", chess.engine.Cp(child_cp - 10), 8, chess.BLACK, rank=2, wdl=lost),
        info("e7e6", chess.engine.Cp(child_cp - 20), 8, chess.BLACK, rank=3, wdl=lost),
    ]), after, after.parse_san("dxe4"), 3, preview_limit, False)
    discovery = [info("e2e4", chess.engine.Cp(600 + d - 13), d, wdl=won) for d in range(11, 14)]
    confirmed = corroborates and preview_rank == 1
    if confirmed:
        discovery += [info("e2e4", chess.engine.Cp(604), d, wdl=won) for d in range(14, 19)]
    else:
        discovery += [info("b1c3", chess.engine.Cp(680), d, wdl=won) for d in range(14, 19)]
    paired = [line for d in range(16, 19) for line in (
        info("b1c3", chess.engine.Cp(680), d, wdl=won),
        info("e2e4", chess.engine.Cp(620), d, rank=2, wdl=won),
    )]
    reviewed = _analyze_move(EngineResponses(discovery, paired), board, move, 2,
                             chess.engine.Limit(depth=12, nodes=100_000), False,
                             refinement_max_nodes=2_000_000, preview=preview,
                             preview_neighbors=(previous, following))
    if confirmed:
        assert reviewed.tier == MoveTier.T2 and reviewed.played.depth == 13
        assert reviewed.played.score.score() == 600 and reviewed.top_moves[0] == reviewed.played
    else:
        assert reviewed.tier == MoveTier.T3 and reviewed.cp_loss == 60
        assert reviewed.top_moves[0].uci == "b1c3" and reviewed.played.depth == 18


def test_saturated_cp_tie_requires_full_unrestricted_discovery():
    won = chess.engine.Wdl(1000, 0, 0)
    preview = preview_for("e2e4", 600, 595, won, won)
    discovery = [info("e2e4", chess.engine.Cp(600), depth=d, wdl=won) for d in range(11, 17)]
    discovery += [info("g1f3", chess.engine.Cp(700), depth=22, wdl=won)]
    pair = [
        info("g1f3", chess.engine.Cp(700), depth=21, wdl=won),
        info("e2e4", chess.engine.Cp(640), depth=21, rank=2, wdl=won),
    ]
    engine = EngineResponses(discovery, pair)
    reviewed = final_review(engine, "e2e4", preview)
    assert reviewed.tier == MoveTier.T3 and reviewed.cp_loss == 60
    assert reviewed.top_moves[0].uci == "g1f3" and reviewed.played.depth == 21
    assert all(search[4] == 1_200_000 for search in engine.roots)


def test_cp_capped_t5_is_stable_despite_large_cp_variation():
    won = chess.engine.Wdl(1000, 0, 0)
    preview = preview_for("d2d4", 900, 400, won, won)
    paired = [line for d in (11, 12) for line in (
        info("e2e4", chess.engine.Cp(1200), depth=d, wdl=won),
        info("d2d4", chess.engine.Cp(500), depth=d, rank=2, wdl=won),
    )]
    move = final_review(EngineResponses(paired), "d2d4", preview)
    assert move.tier == MoveTier.T5 and move.quality_loss == 0.25


def test_consistent_clear_mistake_can_finish_in_one_pair():
    win, loss = chess.engine.Wdl(1000, 0, 0), chess.engine.Wdl(0, 0, 1000)
    preview = preview_for("d2d4", 250, -250, win, loss)
    paired = [line for d in (12, 13) for line in (
        info("e2e4", chess.engine.Cp(250), depth=d, wdl=win),
        info("d2d4", chess.engine.Cp(-250), depth=d, rank=2, wdl=loss),
    )]
    move = final_review(EngineResponses(paired), "d2d4", preview)
    assert move.tier == MoveTier.T6 and move.expected_score_loss == 1.0


@pytest.mark.parametrize("with_reply", [True, False])
def test_saturated_best_still_verifies_unsaturated_played_score(with_reply):
    won, draw = chess.engine.Wdl(1000, 0, 0), chess.engine.Wdl(0, 1000, 0)
    preview = preview_for("d2d4", 250, 0, won, draw)
    board = chess.Board()
    move = board.parse_san("d4")
    after = board.copy()
    after.push(move)
    following = None
    if with_reply:
        following = _analyze_move(EngineResponses([
            info(uci, chess.engine.Cp(0), depth=8, color=chess.BLACK, rank=rank, wdl=draw)
            for rank, uci in enumerate(("g8f6", "d7d5", "e7e6"), 1)
        ]), after, after.parse_san("Nf6"), 1, chess.engine.Limit(depth=8, nodes=20_000), False)
    discovery = [info("c2c4", chess.engine.Cp(250), depth=22, wdl=won)]
    pair = [line for d in range(11, 21) for line in (
        info("c2c4", chess.engine.Cp(250), depth=d, wdl=won),
        info("d2d4", chess.engine.Cp(40 if d >= 17 else 0), depth=d, rank=2,
             wdl=chess.engine.Wdl(200, 800, 0) if d >= 17 else draw),
    )]
    engine = EngineResponses(discovery, pair)
    reviewed = _analyze_move(engine, board, move, 0,
                             chess.engine.Limit(depth=12, nodes=100_000), False,
                             refinement_max_nodes=2_000_000, preview=preview,
                             preview_neighbors=(None, following))
    assert reviewed.tier == MoveTier.T6 and reviewed.expected_score_loss == 0.4
    assert reviewed.played.depth == reviewed.top_moves[0].depth == 20
    assert reviewed.top_moves[0].uci == "c2c4" and engine.tokens[0] is not engine.tokens[1]
    assert engine.roots[1][4] == 1_200_000


def test_saturated_preview_that_leaves_saturation_requires_independent_review():
    won, lost = chess.engine.Wdl(1000, 0, 0), chess.engine.Wdl(0, 0, 1000)
    preview = preview_for("d2d4", 500, -500, won, lost)
    pair = [line for d in (11, 12, 13) for line in (
        info("e2e4", chess.engine.Cp(250), depth=d, wdl=chess.engine.Wdl(970, 30, 0)),
        info("d2d4", chess.engine.Cp(-500), depth=d, rank=2, wdl=lost),
    )]
    discovery = [info("g1f3", chess.engine.Cp(250), depth=22, wdl=won)]
    deep = [
        info("g1f3", chess.engine.Cp(250), depth=20, wdl=won),
        info("d2d4", chess.engine.Cp(40), depth=20, rank=2, wdl=chess.engine.Wdl(200, 800, 0)),
    ]
    reviewed = final_review(EngineResponses(pair, discovery, deep), "d2d4", preview)
    assert reviewed.tier == MoveTier.T6 and reviewed.expected_score_loss == 0.4
    assert reviewed.top_moves[0].uci == "g1f3" and reviewed.played.depth == 20


def test_potential_severe_loss_is_compared_at_independent_deep_root():
    best_wdl = chess.engine.Wdl(500, 500, 0)
    played_wdl = chess.engine.Wdl(100, 900, 0)
    preview = preview_for("d2d4", 100, 0, best_wdl, played_wdl)
    discovery = [info("e2e4", chess.engine.Cp(220), depth=22, wdl=chess.engine.Wdl(1000, 0, 0))]
    # The high-cap pair stays in progress until the loss is corroborated.
    deep_pair = [line for d in (16, 17, 18) for line in (
        info("e2e4", chess.engine.Cp(220), depth=d, wdl=chess.engine.Wdl(1000, 0, 0)),
        info("d2d4", chess.engine.Cp(0), depth=d, rank=2, wdl=chess.engine.Wdl(0, 1000, 0)),
    )]
    move = final_review(EngineResponses(discovery, deep_pair), "d2d4", preview)
    assert move.tier == MoveTier.T6 and move.refined
    assert move.expected_score_loss == 0.5
    assert move.played.depth == move.top_moves[0].depth == 18


def test_narrow_t4_is_not_finalized_before_the_severe_tactical_iteration():
    draw = chess.engine.Wdl(0, 1000, 0)
    edge = chess.engine.Wdl(160, 840, 0)
    preview = preview_for("d2d4", 80, 50, edge, draw)
    assert preview.tier == MoveTier.T4
    discovery = [info("e2e4", chess.engine.Cp(220), depth=22, wdl=chess.engine.Wdl(1000, 0, 0))]
    early = [line for d in (12, 13, 14) for line in (
        info("e2e4", chess.engine.Cp(80), depth=d, wdl=edge),
        info("d2d4", chess.engine.Cp(50), depth=d, rank=2, wdl=draw),
    )]
    deep = [line for d in (15, 16, 17, 18) for line in (
        info("e2e4", chess.engine.Cp(220), depth=d, wdl=chess.engine.Wdl(1000, 0, 0)),
        info("d2d4", chess.engine.Cp(0), depth=d, rank=2, wdl=draw),
    )]
    move = final_review(EngineResponses(discovery, early + deep), "d2d4", preview)
    assert move.tier == MoveTier.T6 and move.expected_score_loss == 0.5
    assert move.played.depth == move.top_moves[0].depth == 18


def test_good_move_outside_preview_discovers_a_stronger_alternative():
    draw = chess.engine.Wdl(0, 1000, 0)
    edge = chess.engine.Wdl(160, 840, 0)
    win = chess.engine.Wdl(1000, 0, 0)
    preview = preview_outside_candidates("a2a3", 80, 50, edge, draw)
    assert preview.tier == MoveTier.T4 and preview.played.rank == 0
    discovery = [info("c2c4", chess.engine.Cp(220), depth=20, wdl=win)]
    pair = [line for d in (16, 17, 18) for line in (
        info("c2c4", chess.engine.Cp(220), depth=d, wdl=win),
        info("a2a3", chess.engine.Cp(0), depth=d, rank=2, wdl=draw),
    )]
    reviewed = final_review(EngineResponses(discovery, pair), "a2a3", preview)
    assert reviewed.tier == MoveTier.T6 and reviewed.expected_score_loss == 0.5
    assert reviewed.top_moves[0].uci == "c2c4"
    assert reviewed.played.depth == reviewed.top_moves[0].depth == 18


@pytest.mark.parametrize(("discovery_depth", "global_cp", "global_wdl", "tier", "depth"), [
    (22, 710, chess.engine.Wdl(1000, 0, 0), MoveTier.T3, 13),
    (22, 780, chess.engine.Wdl(1000, 0, 0), MoveTier.T6, 18),
    (22, 710, chess.engine.Wdl(900, 100, 0), MoveTier.T6, 18),
    (16, 710, chess.engine.Wdl(1000, 0, 0), MoveTier.T6, 18),
])
def test_interior_pair_requires_independent_score_and_depth_agreement(discovery_depth, global_cp, global_wdl, tier, depth):
    win, lost = chess.engine.Wdl(1000, 0, 0), chess.engine.Wdl(0, 0, 1000)
    preview = preview_outside_candidates("a2a3", 600, 440, win, win)
    assert preview.tier == MoveTier.T4 and preview.played.rank == 0
    discovery = [info("c2c4", chess.engine.Cp(global_cp), depth=discovery_depth, wdl=global_wdl)]
    early = [line for d in (11, 12, 13) for line in (
        info("c2c4", chess.engine.Cp(710), depth=d, wdl=win),
        info("a2a3", chess.engine.Cp(650), depth=d, rank=2, wdl=win),
    )]
    deep = [line for d in range(14, 19) for line in (
        info("c2c4", chess.engine.Cp(780), depth=d, wdl=win),
        info("a2a3", chess.engine.Cp(-250), depth=d, rank=2, wdl=lost),
    )]
    reviewed = final_review(EngineResponses(discovery, early + deep), "a2a3", preview)
    assert reviewed.tier == tier and reviewed.refined
    assert reviewed.top_moves[0].uci == "c2c4"
    assert reviewed.played.depth == reviewed.top_moves[0].depth == depth
    assert reviewed.expected_score_loss == (0 if tier == MoveTier.T3 else 1.0)


def test_independent_discovery_confirms_stable_interior_grade_change():
    win = chess.engine.Wdl(1000, 0, 0)
    preview = preview_for("d2d4", 600, 506, win, win)
    shallow = [line for d in (11, 12) for line in (
        info("e2e4", chess.engine.Cp(600), depth=d, wdl=win),
        info("d2d4", chess.engine.Cp(506), depth=d, rank=2, wdl=win),
    )]
    discovery = [info("c2c4", chess.engine.Cp(700), depth=d, wdl=win) for d in (14, 15, 16)]
    pair = [line for d in range(13, 19) for line in (
        info("c2c4", chess.engine.Cp(700), depth=d, wdl=win),
        info("d2d4", chess.engine.Cp(530), depth=d, rank=2, wdl=win),
    )]
    reviewed = final_review(EngineResponses(shallow, discovery, pair), "d2d4", preview)
    assert reviewed.tier == MoveTier.T4 and reviewed.cp_loss == 170 and reviewed.refined
    assert reviewed.top_moves[0].uci == "c2c4"
    assert reviewed.played.depth == reviewed.top_moves[0].depth == 15


def test_precision_shortened_alternative_must_rediscover_a_near_tie():
    win = chess.engine.Wdl(1000, 0, 0)
    preview = preview_outside_candidates("a2a3", 600, 575, win, win)
    assert preview.tier == MoveTier.T3 and preview.played.rank == 0
    discovery = [info("e2e4", chess.engine.Cp(600), depth=d, wdl=win) for d in range(13, 17)]
    near_tie = [line for d in (17, 18) for line in (
        info("e2e4", chess.engine.Cp(600), depth=d, wdl=win),
        info("a2a3", chess.engine.Cp(590), depth=d, rank=2, wdl=win),
    )]
    rediscovered = [info("c2c4", chess.engine.Cp(700), depth=d, wdl=win) for d in (18, 19, 20)]
    checked = [
        info("c2c4", chess.engine.Cp(700), depth=20, wdl=win),
        info("a2a3", chess.engine.Cp(640), depth=20, rank=2, wdl=win),
    ]
    reviewed = final_review(EngineResponses(discovery, near_tie, rediscovered, checked), "a2a3", preview)
    assert reviewed.tier == MoveTier.T3 and reviewed.cp_loss == 60
    assert reviewed.top_moves[0].uci == "c2c4" and reviewed.played.depth == 20


@pytest.mark.parametrize("stable", [True, False])
def test_independent_t3_confirms_the_discovered_alternative_or_keeps_searching(stable):
    win = chess.engine.Wdl(1000, 0, 0)
    preview = preview_outside_candidates("a2a3", 600, 575, win, win)
    discovery = [info("c2c4", chess.engine.Cp(700), depth=d, wdl=win) for d in (16, 17, 18)]
    early = [line for d in range(10, 15) for line in (
        info("c2c4", chess.engine.Cp(700), depth=d, wdl=win),
        info("a2a3", chess.engine.Cp(640 if stable or d > 10 else 695), depth=d, rank=2, wdl=win),
    )]
    deeper = [line for d in (15, 16, 17, 18) for line in (
        info("c2c4", chess.engine.Cp(700), depth=d, wdl=win),
        info("a2a3", chess.engine.Cp(630 if stable else 550), depth=d, rank=2, wdl=win),
    )]
    reviewed = final_review(EngineResponses(discovery, early + deeper), "a2a3", preview)
    assert reviewed.top_moves[0].uci == "c2c4"
    assert reviewed.tier == (MoveTier.T3 if stable else MoveTier.T4)
    assert reviewed.played.depth == (14 if stable else 18)
    assert reviewed.cp_loss == (60 if stable else 150)


def test_near_preview_tie_does_not_hide_a_late_stronger_alternative():
    draw = chess.engine.Wdl(0, 1000, 0)
    edge = chess.engine.Wdl(400, 600, 0)
    win = chess.engine.Wdl(1000, 0, 0)
    preview = preview_for("d2d4", 30, 25, draw, draw)
    discovery = [info("e2e4", chess.engine.Cp(100), depth=14, wdl=edge)]
    discovery += [info("c2c4", chess.engine.Cp(220), depth=d, wdl=win) for d in (18, 19, 20)]
    pair = [line for d in (12, 13, 14, 18, 19, 20) for line in (
        info("c2c4", chess.engine.Cp(220 if d >= 18 else 100), depth=d, wdl=win if d >= 18 else edge),
        info("d2d4", chess.engine.Cp(0), depth=d, rank=2, wdl=draw),
    )]
    reviewed = final_review(EngineResponses(discovery, pair), "d2d4", preview)
    assert reviewed.tier == MoveTier.T6 and reviewed.expected_score_loss == 0.5
    assert reviewed.top_moves[0].uci == "c2c4" and reviewed.played.depth == 20


def test_shortened_independent_alternative_cannot_finalize_a_near_tie():
    win, draw = chess.engine.Wdl(1000, 0, 0), chess.engine.Wdl(0, 1000, 0)
    preview = preview_for("d2d4", 220, 0, win, draw)
    discovery = [info("e2e4", chess.engine.Cp(220), depth=d, wdl=win) for d in range(13, 17)]
    near_tie = [
        info("e2e4", chess.engine.Cp(35), depth=20, wdl=draw),
        info("d2d4", chess.engine.Cp(30), depth=20, rank=2, wdl=draw),
    ]
    rediscovered = [info("c2c4", chess.engine.Cp(250), depth=22, wdl=win)]
    deep = [
        info("c2c4", chess.engine.Cp(250), depth=20, wdl=win),
        info("d2d4", chess.engine.Cp(0), depth=20, rank=2, wdl=draw),
    ]
    engine = EngineResponses(discovery, near_tie, rediscovered, deep)
    reviewed = final_review(engine, "d2d4", preview)
    assert reviewed.tier == MoveTier.T6 and reviewed.expected_score_loss == 0.5
    assert reviewed.top_moves[0].uci == "c2c4" and reviewed.played.depth == 20
    assert [search[4] for search in engine.roots] == [900_000, 1_200_000, 1_200_000, 1_200_000]
    assert len(set(engine.tokens)) == 4


def test_deep_discovery_can_clear_a_false_shallow_mistake():
    win, draw = chess.engine.Wdl(1000, 0, 0), chess.engine.Wdl(0, 1000, 0)
    preview = preview_for("d2d4", 220, 0, win, draw)
    corrected = [info("d2d4", chess.engine.Cp(80), depth=d) for d in (14, 15, 16)]
    rediscovered = [info("d2d4", chess.engine.Cp(80), depth=22)]
    engine = EngineResponses(corrected, rediscovered)
    move = final_review(engine, "d2d4", preview)
    assert move.tier == MoveTier.T2 and move.expected_score_loss == 0
    assert move.refined and move.played.depth == 22
    assert [search[4] for search in engine.roots] == [900_000, 1_200_000]


@pytest.mark.skipif(shutil.which(STOCKFISH_PATH) is None, reason="Stockfish is not installed")
def test_immortal_game_tactical_horizon_does_not_make_e5_a_blunder():
    # The shallow pair sees a perpetual after 19.e5 Qxa1+; the deeper
    # defense 20.Ke2 is missed if a fluctuating T6 is accepted early.
    board = chess.Board()
    moves = ("e4 e5 f4 exf4 Bc4 Qh4+ Kf1 b5 Bxb5 Nf6 Nf3 Qh6 d3 Nh5 Nh4 Qg5 "
             "Nf5 c6 g4 Nf6 Rg1 cxb5 h4 Qg6 h5 Qg5 Qf3 Ng8 Bxf4 Qf6 Nc3 Bc5 "
             "Nd5 Qxb2 Bd6 Bxg1")
    for san in moves.split():
        board.push_san(san)
    actual = board.parse_san("e5")
    with ReviewEngine.popen_uci(STOCKFISH_PATH) as engine:
        engine.configure({"Threads": 1, "Hash": 128, "UCI_ShowWDL": True})
        preview = _analyze_move(engine, board.copy(), actual, 36,
                                chess.engine.Limit(depth=8, nodes=20_000), False, object())
        after = board.copy()
        after.push(actual)
        following = _analyze_move(engine, after, after.parse_san("Qxa1+"), 37,
                                  chess.engine.Limit(depth=8, nodes=20_000), False, object())
        reviewed = _analyze_move(engine, board, actual, 36,
                                 chess.engine.Limit(depth=12, nodes=100_000), False, object(),
                                 refinement_max_nodes=2_000_000, preview=preview,
                                 preview_neighbors=(None, following))
    assert reviewed.tier in (MoveTier.T2, MoveTier.T3)
    assert reviewed.expected_score_loss <= 0.05
    assert reviewed.played.depth == reviewed.top_moves[0].depth


def test_saturated_excelling_move_rechecks_the_global_best():
    won = chess.engine.Wdl(1000, 0, 0)
    preview = preview_for("d2d4", 600, 540, won, won)
    shallow = [line for d in (11, 12) for line in (
        info("e2e4", chess.engine.Cp(600), depth=d, wdl=won),
        info("d2d4", chess.engine.Cp(540), depth=d, rank=2, wdl=won),
    )]
    deep = [info("d2d4", chess.engine.Cp(620), depth=d, wdl=won) for d in (14, 15, 16)]
    move = final_review(EngineResponses(shallow, deep), "d2d4", preview)
    assert move.tier == MoveTier.T2 and move.refined and move.played.depth == 16


def test_unconfirmed_precision_search_does_not_keep_a_shallow_grade():
    win, draw = chess.engine.Wdl(1000, 0, 0), chess.engine.Wdl(0, 1000, 0)
    preview = preview_for("d2d4", 220, 0, win, draw)
    discovery = [info("e2e4", chess.engine.Cp(220), depth=22, wdl=win)]
    move = final_review(EngineResponses(discovery, []), "d2d4", preview)
    assert move.tier is None and move.expected_score_loss is None and move.quality_loss is None
    assert move.refined and move.uncertainty == "refinement_inconclusive"


def test_unique_best_move_has_unrestricted_alternative_evidence():
    win, draw = chess.engine.Wdl(1000, 0, 0), chess.engine.Wdl(0, 1000, 0)
    preview = preview_for("e2e4", 220, 0, win, draw)
    assert preview.is_only_best
    discovered = [info("e2e4", chess.engine.Cp(220), depth=d, wdl=win) for d in (14, 15, 16)]
    alternatives = [info("e2e4", chess.engine.Cp(220), depth=12, wdl=win),
                    info("d2d4", chess.engine.Cp(0), depth=12, rank=2, wdl=draw)]
    move = final_review(EngineResponses(discovered, alternatives), "e2e4", preview)
    assert move.tier == MoveTier.T2 and move.is_only_best and move.refined
    assert len(move.top_moves) == 2 and move.top_moves[1].depth == move.played.depth


@pytest.mark.parametrize(("best", "played", "best_ep", "played_ep", "tier", "penalty"), [
    (chess.engine.Cp(30), chess.engine.Cp(10), .51, .50, MoveTier.T2, .01),
    (chess.engine.Cp(31), chess.engine.Cp(10), .51, .50, MoveTier.T3, .01),
    (chess.engine.Cp(-431), chess.engine.Cp(-898), 0., 0., MoveTier.T5, .25),
    (chess.engine.Cp(431), chess.engine.Cp(211), 1., 1., MoveTier.T5, .1133),
    (chess.engine.Cp(-500), chess.engine.Mate(-2), 0., 0., MoveTier.T5, .15),
    (chess.engine.Cp(200), chess.engine.Cp(-10), .9, .5, MoveTier.T6, .4),
])
def test_quality_penalty_keeps_raw_wdl_separate(best, played, best_ep, played_ep, tier, penalty):
    result = _assess_scores(best, played, best_ep, played_ep)
    assert result.tier == tier and result.quality_loss == penalty
    assert result.expected_loss == round(best_ep - played_ep, 4)


def test_checkmate_is_not_a_centipawn_score_and_move_number_comes_from_fen():
    board = chess.Board("7k/5Q2/6K1/8/8/8/8/8 w - - 0 42")
    engine = EngineResponses([info("f7g7", chess.engine.Mate(1)),
                              info("f7f8", chess.engine.Mate(1), rank=2)])
    move = _analyze_move(engine, board, chess.Move.from_uci("f7g7"), 0, chess.engine.Limit(depth=12), False)
    assert board.is_checkmate()
    assert move.move_number == 42 and move.san == "Qg7#"
    assert move.tier == MoveTier.T2 and move.expected_score_loss == 0
    assert move.cp_loss is None
    assert move.to_dict()["played"]["mate"] == 1
    assert move.to_dict()["played"]["cp"] is None
    assert move.to_dict()["played"]["wdl"] == {"wins": 1000, "draws": 0, "losses": 0}


def test_only_legal_move_and_book_are_excluded_from_accuracy():
    board = chess.Board("7k/8/5K2/8/8/8/8/7R b - - 0 1")
    engine = EngineResponses([info("h8g8", chess.engine.Cp(-500), color=chess.BLACK)])
    forced = _analyze_move(engine, board, chess.Move.from_uci("h8g8"), 0, chess.engine.Limit(depth=12), False)
    assert forced.tier == MoveTier.TF
    assert not forced.is_only_best
    assert _compute_accuracy([forced]) is None
    book = replace(forced, tier=MoveTier.TH)
    assert _compute_accuracy([forced, book]) is None
    strong = replace(forced, tier=MoveTier.T2)
    weak = replace(forced, tier=MoveTier.T5, expected_score_loss=0.0, quality_loss=0.25)
    assert _compute_accuracy([strong, book]) == 100
    assert 0 < _compute_accuracy([strong, weak, book]) < 100
    assert _compute_accuracy([replace(weak, tier=MoveTier.T6, quality_loss=1.0)]) == 0
