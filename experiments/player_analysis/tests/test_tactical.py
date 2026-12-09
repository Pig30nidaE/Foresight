from dataclasses import replace
import json
from pathlib import Path

import chess
import pytest

from experiments.player_analysis.contracts import Assessment, DecisionRecord, GameRevision
from experiments.player_analysis.tactical import audit_tactical_decision, TACTICAL_CAPABILITIES

CONFIG = {"sound_loss_threshold": .05, "max_horizon": 3}
GIFT = "6k1/7p/8/8/8/3B4/8/4K3 w - - 0 1"


def records(fen, moves, ply=1):
    board = chess.Board(fen)
    game = GameRevision("test", "game", "rev", "hash", fen, None, None, "w", "b",
                        None, None, "", None, None, "unknown", "*", None,
                        "standard", "synthetic", tuple(moves), "complete")
    for uci in moves[:ply - 1]:
        board.push_uci(uci)
    decision = DecisionRecord("rev", ply, "w" if board.turn else "b",
                              "white" if board.turn else "black", board.fen(en_passant="fen"),
                              moves[ply - 1], None, None, None, "unknown", "test")
    return game, decision


class Evaluator:
    policy = {"policy_id": "injected", "nodes": 42}

    def __init__(self, outcomes=None, pvs=None):
        self.outcomes = outcomes or {}
        self.pvs = pvs or {}
        self.calls = []

    def assess(self, game, decision):
        board = chess.Board(game.initial_fen)
        for move in game.moves[:decision.ply - 1]:
            board.push_uci(move)
        assert board.fen(en_passant="fen") == decision.before_fen
        assert game.moves[decision.ply - 1] == decision.actual_uci
        assert chess.Move.from_uci(decision.actual_uci) in board.legal_moves
        self.calls.append((game, decision))
        status, loss = self.outcomes.get(decision.actual_uci, ("ok", 0.0))
        pv = self.pvs.get(decision.actual_uci, [decision.actual_uci])
        return Assessment(decision.revision_id, decision.ply, decision.actor, "injected", status,
                          best={"uci": decision.actual_uci}, actual={"uci": decision.actual_uci, "pv": pv},
                          expected_score_loss=loss if status == "ok" else None)


def get(observations, name, stage, role=None):
    return next(o for o in observations if o.situation == name and o.stage == stage
                and (role is None or o.role == role))


@pytest.mark.parametrize("status,loss,expected", [("ok", .01, True), ("ok", .2, False),
                                                  ("unstable", None, None), ("error", None, None)])
def test_forced_candidate_and_replay(status, loss, expected):
    game, decision = records(GIFT, ["e1e2"])
    original = game.moves
    evaluator = Evaluator({"d3h7": (status, loss)})
    obs = audit_tactical_decision(game, decision, evaluator, CONFIG)
    opportunity = get(obs, "greek_gift_engine", "opportunity")
    assert opportunity.truth is expected
    candidate = opportunity.evidence["candidates"][0]
    assert candidate["candidate_uci"] == "d3h7"
    assert candidate["original_revision_id"] == "rev" and candidate["original_ply"] == 1
    assert candidate["assessment"]["status"] == status
    assert candidate["search_policy"] == evaluator.policy
    assert evaluator.calls[0][0].initial_fen == game.initial_fen
    assert evaluator.calls[0][0].revision_id != game.revision_id
    assert game.moves == original and decision.actual_uci == "e1e2"
    assert get(obs, "greek_gift_engine", "played").truth is False


def test_counterfactual_preserves_nonempty_history():
    fen = "6k1/7p/8/8/8/3B4/8/4K3 b - - 0 1"
    game, decision = records(fen, ["g8f8", "e1e2"], 2)
    # Restore king to g8 with a longer legal history before the audited move.
    game, decision = records(fen, ["g8f8", "e1e2", "f8g8", "e2e3"], 4)
    evaluator = Evaluator()
    obs = audit_tactical_decision(game, decision, evaluator, CONFIG)
    candidate = get(obs, "greek_gift_engine", "opportunity").evidence["candidates"][0]
    counterfactual = next(g for g, d in evaluator.calls if d.revision_id == candidate["counterfactual_revision_id"])
    assert counterfactual.moves == ("g8f8", "e1e2", "f8g8", "d3h7")


@pytest.mark.parametrize("reply,accepted", [("g8h7", True), ("g8f8", False)])
def test_defender_response_and_quality_are_distinct(reply, accepted):
    game, decision = records(GIFT, ["d3h7", reply, "e1e2"], 2)
    evaluator = Evaluator({"d3h7": ("ok", .2), reply: ("ok", .01)},
                          {"d3h7": ["d3h7", reply, "e1e2", "h7g6"] if accepted else
                           ["d3h7", reply, "e1e2", "f8e7"]})
    obs = audit_tactical_decision(game, decision, evaluator, CONFIG)
    assert get(obs, "greek_gift_engine", "response", "defender").truth is accepted
    assert get(obs, "greek_gift_engine", "response_quality", "defender").truth is True
    assert get(obs, "opponent_sacrifice_engine", "compensation").truth is False
    assert get(obs, "opponent_sacrifice_engine", "response_quality").truth is True


def test_black_gift_followup_and_no_reply():
    fen = "4k3/8/3b4/8/8/8/7P/6K1 b - - 0 1"
    game, decision = records(fen, ["d6h2", "g1h2", "e8e7"])
    obs = audit_tactical_decision(game, decision, Evaluator(), CONFIG)
    assert get(obs, "greek_gift_engine", "played").truth is True
    assert get(obs, "greek_gift_engine", "response").evidence["response"] == "accept"
    assert get(obs, "greek_gift_engine", "followup").evidence["move"] == "e8e7"
    game, decision = records(fen, ["d6h2"])
    obs = audit_tactical_decision(game, decision, Evaluator(), CONFIG)
    assert get(obs, "greek_gift_engine", "response").evidence["response"] == "no-reply"
    assert get(obs, "opponent_sacrifice_engine", "response").truth is None


def test_en_passant_and_incomplete_pv_are_unknown():
    fen = "4k3/3p4/8/4P3/8/8/8/4K3 b - - 0 1"
    game, decision = records(fen, ["d7d5", "e5d6"], 2)
    obs = audit_tactical_decision(game, decision, Evaluator(), CONFIG)
    investment = get(obs, "opponent_sacrifice_engine", "investment")
    assert investment.truth is True and "e5d6" in investment.evidence["legal_capture_offers"]
    assert get(obs, "opponent_sacrifice_engine", "response").truth is True
    assert get(obs, "opponent_sacrifice_engine", "compensation").truth is None

@pytest.mark.parametrize("status,loss,expected", [("ok", .01, True), ("ok", .2, False),
                                                  ("unstable", None, None)])
def test_sacrifice_compensation_is_separate_from_response_quality(status, loss, expected):
    game, decision = records(GIFT, ["d3h7", "g8h7", "e1e2"], 2)
    evaluator = Evaluator({"d3h7": (status, loss), "g8h7": ("ok", .2)},
                          {"d3h7": ["d3h7", "g8h7", "e1e2", "h7g6"]})
    obs = audit_tactical_decision(game, decision, evaluator, CONFIG)
    assert get(obs, "opponent_sacrifice_engine", "compensation").truth is expected
    assert get(obs, "opponent_sacrifice_engine", "response_quality").truth is False


def test_delayed_pv_investment_and_noncandidate_unknown():
    fen = "r3k3/8/8/8/8/8/8/R3K3 w - - 0 1"
    moves = ["a1b1", "a8a2", "b1b2", "a2b2"]
    game, decision = records(fen, moves, 2)
    obs = audit_tactical_decision(game, decision, Evaluator(pvs={"a1b1": moves}), CONFIG)
    investment = get(obs, "opponent_sacrifice_engine", "investment")
    assert investment.truth is True and investment.evidence["pv_material_minimum"] < 0
    assert investment.evidence["legal_capture_offers"] == []
    assert get(obs, "opponent_sacrifice_engine", "response").evidence["response"] == "decline"
    assert get(obs, "opponent_sacrifice_engine", "compensation").truth is True
    game, decision = records(chess.STARTING_FEN, ["e2e4", "e7e5"], 2)
    obs = audit_tactical_decision(game, decision, Evaluator(), CONFIG)
    assert get(obs, "opponent_sacrifice_engine", "investment").truth is None
    assert get(obs, "greek_gift_engine", "opportunity").truth is None
    assert "unmeasured" in TACTICAL_CAPABILITIES["greek_gift"]


def test_replay_rejects_mismatched_fen_and_illegal_followup():
    game, decision = records(GIFT, ["d3h7", "g8h7"])
    with pytest.raises(ValueError):
        audit_tactical_decision(game, replace(decision, before_fen=chess.STARTING_FEN), Evaluator(), CONFIG)
    bad = replace(game, moves=("d3h7", "e8e7"))
    with pytest.raises(ValueError):
        audit_tactical_decision(bad, decision, Evaluator(), CONFIG)


def test_challenge_positions_replay_and_mate():
    path = Path(__file__).parents[1] / "configs" / "tactical_challenge.json"
    challenge = json.loads(path.read_text())
    assert challenge["label"] == "synthetic-semantic-challenge-not-expert-validated-not-population"
    for case in challenge["cases"]:
        board = chess.Board(case["initial_fen"])
        assert board.is_valid(), case["id"]
        assert 1 <= case["focus_ply"] <= len(case["moves"])
        for uci in case["moves"]:
            move = chess.Move.from_uci(uci)
            assert move in board.legal_moves, (case["id"], uci)
            board.push(move)
        if case["expected"] == "checkmate-no-reply":
            assert board.is_checkmate()
