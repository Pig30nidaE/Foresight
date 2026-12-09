from dataclasses import replace
import json

import chess
import chess.engine
import pytest

from experiments.player_analysis.contracts import DecisionRecord, GameRevision
from experiments.player_analysis.evaluation import EngineEvaluator

POLICY = {"policy_id": "test", "nodes": 100, "threads": 1, "hash_mb": 1,
          "multipv": 1, "mistake_threshold": .1, "wdl_model": "sf16.1"}


def records(moves, ply=1, fen=chess.STARTING_FEN):
    board = chess.Board(fen)
    for move in moves[:ply - 1]:
        board.push_uci(move)
    game = GameRevision("chess.com", "game", "rev", "hash", fen, None, None, "w", "b",
                        None, None, "60+0", 60, 0, "chess.com_simple_fischer", "*", None,
                        "standard", "test", tuple(moves), "complete")
    decision = DecisionRecord("rev", ply, "w" if board.turn else "b", "white" if board.turn else "black",
                              board.fen(en_passant="fen"), moves[ply - 1], None, None, None, "unknown", "test")
    return game, decision


class FakeEngine:
    def __init__(self, best, actual):
        self.best, self.actual = best, actual
        self.calls = []

    def configure(self, options):
        assert options == {"Clear Hash": None}

    def analyse(self, board, limit, multipv, root_moves, game):
        self.calls.append((board.copy(), root_moves))
        value = self.actual if root_moves else self.best
        if isinstance(value, Exception):
            raise value
        if value is None:
            return [{}]
        move = root_moves[0] if root_moves else next(iter(board.legal_moves))
        return [{"score": chess.engine.PovScore(value, board.turn), "pv": [move]}]


def evaluator(best, actual, cache=None):
    ev = EngineEvaluator("unused", POLICY, cache)
    ev.engine = FakeEngine(best, actual)
    ev.metadata["binary_sha256"] = "engine-hash"
    return ev


@pytest.mark.parametrize("moves,ply", [(["e2e4"], 1), (["e2e4", "e7e5"], 2)])
def test_actor_pov_and_forced_actual_even_outside_multipv(moves, ply):
    game, decision = records(moves, ply)
    ev = evaluator(chess.engine.Cp(200), chess.engine.Cp(-200))
    result = ev.assess(game, decision, .25)
    assert result.status == "ok" and result.mistake
    assert result.best["cp"] == 200 and result.actual["cp"] == -200
    assert result.actual["uci"] == decision.actual_uci
    assert result.best["uci"] != result.actual["uci"]
    assert result.expected_score_loss > 0 and result.selection_probability == .25
    assert ev.engine.calls[1][1] == [chess.Move.from_uci(decision.actual_uci)]


def test_mate_equal_and_unstable():
    game, decision = records(["e2e4"])
    result = evaluator(chess.engine.Mate(3), chess.engine.Cp(0)).assess(game, decision)
    assert result.best["mate"] == 3 and result.best["cp"] is None and result.cp_loss is None
    equal = evaluator(chess.engine.Cp(20), chess.engine.Cp(20)).assess(game, decision)
    assert equal.expected_score_loss == 0 and equal.mistake is False
    unstable = evaluator(chess.engine.Cp(-300), chess.engine.Cp(300)).assess(game, decision)
    assert unstable.status == "unstable" and unstable.mistake is None and unstable.expected_score_loss is None


def test_cache_uses_repetition_history_and_probability(tmp_path):
    moves = ["g1f3", "g8f6", "f3g1", "f6g8", "e2e4"]
    game, decision = records(moves, 5)
    ev = evaluator(chess.engine.Cp(10), chess.engine.Cp(0), tmp_path)
    first = ev.assess(game, decision, .25)
    cached = ev.assess(game, decision, .5)
    assert cached.selection_probability == .5 and len(ev.engine.calls) == 2
    assert ev.metadata["cache_hits"] == 1 and ev.metadata["cache_misses"] == 1
    assert len(ev.engine.calls[0][0].move_stack) == 4
    # Same FEN, different initial position/history: the halfmove clock is retained.
    other_game, other_decision = records(["e2e4"], fen=decision.before_fen)
    other = ev.assess(other_game, other_decision)
    assert first.cache_key != other.cache_key and len(ev.engine.calls) == 4


def test_incomplete_engine_and_invalid_sample_are_not_normal():
    game, decision = records(["e2e4"])
    for ev in [evaluator(None, None), evaluator(chess.engine.EngineError("crashed"), None)]:
        result = ev.assess(game, decision)
        assert result.status == "error" and result.mistake is None and result.expected_score_loss is None
    with pytest.raises(ValueError):
        evaluator(chess.engine.Cp(0), chess.engine.Cp(0)).assess(game, decision, 0)
    bad = evaluator(chess.engine.Cp(0), chess.engine.Cp(0)).assess(game, replace(decision, actual_uci="e2e3"))
    assert bad.status == "error"


def test_only_legal_move_uses_one_search():
    game, decision = records(["h1h2"], fen="8/8/8/8/8/8/5k1r/7K w - - 0 1")
    ev = evaluator(chess.engine.Cp(0), chess.engine.Cp(200))
    result = ev.assess(game, decision)
    assert result.status == "ok" and result.expected_score_loss == 0
    assert result.best == result.actual and len(ev.engine.calls) == 1


def test_selected_best_move_reuses_unrestricted_result():
    move = next(iter(chess.Board().legal_moves)).uci()
    game, decision = records([move])
    ev = evaluator(chess.engine.Cp(100), chess.engine.Cp(-100))
    result = ev.assess(game, decision)
    assert result.status == "ok" and result.best == result.actual
    assert result.expected_score_loss == 0 and result.mistake is False
    assert len(ev.engine.calls) == 1


@pytest.mark.parametrize("field", ["cache_key", "policy_id", "actual", "status", "loss", "wdl", "pv"])
def test_incompatible_cache_is_explicit_error(tmp_path, field):
    game, decision = records(["e2e4"])
    ev = evaluator(chess.engine.Cp(100), chess.engine.Cp(0), tmp_path)
    result = ev.assess(game, decision)
    path = tmp_path / (result.cache_key + ".json")
    payload = json.loads(path.read_text())
    if field == "actual":
        payload["actual"]["uci"] = "e2e3"
    elif field == "loss":
        payload["expected_score_loss"] = float("nan")
    elif field == "wdl":
        payload["actual"]["wdl"]["wins"] = -1
    elif field == "pv":
        payload["best"]["pv"] = []
    else:
        payload[field] = "wrong"
    path.write_text(json.dumps(payload))
    rejected = ev.assess(game, decision)
    assert rejected.status == "error" and rejected.mistake is None
    assert "cached assessment" in rejected.issues[0]
    assert len(ev.engine.calls) == 2
    assert ev.metadata["cache_hits"] == 0 and ev.metadata["cache_misses"] == 1


def test_unavailable_engine_is_an_explicit_error(tmp_path):
    game, decision = records(["e2e4"])
    with EngineEvaluator(str(tmp_path / "missing"), POLICY) as ev:
        result = ev.assess(game, decision)
    assert result.status == "error" and result.mistake is None
    assert "startup_error" in ev.metadata
