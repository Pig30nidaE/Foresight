from dataclasses import replace

import chess

from experiments.player_analysis.contracts import DecisionRecord, GameRevision
from experiments.player_analysis.situations import detect_situations, SITUATION_CAPABILITIES

CONFIG = {"time_pressure_floor_seconds": 10, "time_pressure_fraction": .1,
          "time_pressure_increment_multiplier": 2}


def records(fen, moves, clock=5):
    board = chess.Board(fen)
    game = GameRevision("chess.com", "game", "rev", "hash", fen, None, None, "w", "b",
                        None, None, "60+0", 60, 0, "chess.com_simple_fischer", "*", None,
                        "standard", "test", tuple(moves), "complete")
    decision = DecisionRecord("rev", 1, "w" if board.turn else "b", "white" if board.turn else "black",
                              board.fen(en_passant="fen"), moves[0], clock, None, None, "unknown", "test")
    return game, decision


def get(obs, name, stage):
    return next(o for o in obs if o.situation == name and o.stage == stage)


def test_opportunity_unplayed_and_true_gift_unknown():
    game, decision = records("6k1/7p/8/8/8/3B4/8/4K3 w - - 0 1", ["e1e2"])
    obs = detect_situations(game, decision, CONFIG)
    assert get(obs, "greek_gift_candidate", "opportunity").truth is True
    assert get(obs, "greek_gift_candidate", "played").truth is False
    assert get(obs, "greek_gift", "opportunity").truth is None
    assert get(obs, "time_pressure", "decision").truth is True


def test_accept_decline_followup_and_missing_reply():
    fen = "6k1/7p/8/8/8/3B4/8/4K3 w - - 0 1"
    for reply, accepted in [("g8h7", True), ("g8f8", False)]:
        game, decision = records(fen, ["d3h7", reply, "e1e2"])
        obs = detect_situations(game, decision, CONFIG)
        response = get(obs, "greek_gift_candidate", "response")
        assert response.truth is accepted and response.related_plies == (1, 2)
        assert get(obs, "greek_gift_candidate", "followup").evidence["move"] == "e1e2"
    game, decision = records(fen, ["d3h7"])
    response = get(detect_situations(game, decision, CONFIG), "greek_gift_candidate", "response")
    assert response.truth is None and response.related_plies == (1,)


def test_black_mirror_and_lookalike():
    game, decision = records("4k3/8/3b4/8/8/8/7P/6K1 b - - 0 1", ["d6h2", "g1h2"])
    obs = detect_situations(game, decision, CONFIG)
    assert get(obs, "greek_gift_candidate", "played").truth is True
    assert get(obs, "greek_gift_candidate", "response").truth is True
    game, decision = records("5k2/7p/8/8/8/3B4/8/4K3 w - - 0 1", ["d3h7"])
    obs = detect_situations(game, decision, CONFIG)
    assert get(obs, "greek_gift_candidate", "opportunity").truth is False
    assert get(obs, "greek_gift", "opportunity").truth is None
    assert SITUATION_CAPABILITIES["sacrifice_compensation"]["support"] == "unsupported"


def test_clocks_and_iqp_sides():
    game, decision = records("4k3/8/8/3p4/8/3P4/8/4K3 w - - 0 1", ["e1e2"], 12)
    obs = detect_situations(game, decision, CONFIG)
    assert get(obs, "time_pressure", "decision").truth is False
    assert get(obs, "iqp_actor", "decision").truth is True
    assert get(obs, "iqp_opponent", "decision").truth is True
    for changed_game, changed_decision in [(replace(game, clock_rule="unknown_or_complex"), decision),
                                           (game, replace(decision, clock_before=None))]:
        assert get(detect_situations(changed_game, changed_decision, CONFIG), "time_pressure", "decision").truth is None
    for status, after in [("inconsistent", 999), ("annotated", None), ("reconstructed", 1)]:
        changed = replace(decision, clock_status=status, clock_after=after)
        assert get(detect_situations(game, changed, CONFIG), "time_pressure", "decision").truth is False
