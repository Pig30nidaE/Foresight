from dataclasses import replace

import chess
import pytest

from experiments.player_analysis.contracts import Assessment, DecisionRecord, GameRevision, SituationObservation
from experiments.player_analysis.reporting import build_report


ACTOR = "pseudonym"
POLICY = {"min_games": 2, "min_opportunities": 3, "bootstrap_replicates": 20, "seed": 7}


def game(rev="r1", result="1-0", status="ok"):
    return GameRevision("chess.com", rev, rev, "hash", chess.Board().fen(en_passant="fen"), None, None, ACTOR, "opponent",
                        None, None, "60", 60, 0, "fischer", result, None, "standard", "source",
                        ("e2e4", "e7e5", "g1f3", "b8c6", "f1c4"), status)


def decision(rev="r1", ply=1):
    board = chess.Board()
    for uci in game().moves[:ply - 1]:
        board.push_uci(uci)
    color = "white" if board.turn else "black"
    return DecisionRecord(rev, ply, ACTOR if color == "white" else "opponent", color,
                          board.fen(en_passant="fen"), game().moves[ply - 1],
                          None, None, None, "unknown", "missing")


def assessment(rev="r1", ply=1, mistake=True, probability=.25, status="ok"):
    return Assessment(rev, ply, ACTOR, "E0", status, actual={"uci": game().moves[ply - 1], "expected_score": .8},
                      expected_score_loss=.2, mistake=mistake, selection_probability=probability)


def obs(ply, truth, rev="r1"):
    return SituationObservation(rev, ply, ACTOR, "time_pressure", "actor", "decision", "opportunity", truth)


def report(games, decisions, assessments=(), observations=()):
    return build_report(list(games), list(decisions), list(assessments), list(observations), ACTOR, POLICY,
                        {"username": "secret", "requested_games": 4, "processed_games": len(games)})


def test_unknown_not_false_weighted_and_rare_abstention():
    ds = [decision(ply=i) for i in (1, 3, 5)]
    result = report([game()], ds, [assessment(), assessment(ply=3, mistake=False, probability=.5)],
                    [obs(1, True), obs(3, False)])
    s = result["situations"][0]
    assert s["denominator"] == {"true": 1, "false": 1, "unknown": 1, "total_decisions": 3}
    assert result["overall"]["weighted_mistake_rate"] == pytest.approx(2 / 3)
    assert result["overall"]["inverse_probability_weight_sum"] == 6
    assert result["overall"]["unevaluated"] == 1
    assert s["weakness_claim"] == "abstain"
    assert "fewer_than_minimum_opportunities" in s["weakness_claim_reasons"]
    assert s["mistake_rate_95ci_game_cluster_bootstrap"]["lower"] is None
    assert "username" not in result["scope"]


def test_outcome_once_per_game_and_distinct_from_engine_score():
    ds = [decision(ply=1), decision(ply=3)]
    result = report([game()], ds, [assessment(), assessment(ply=3)], [obs(1, True), obs(3, True)])
    s = result["situations"][0]
    assert s["actual_outcomes"] == {"wins": 1, "draws": 0, "losses": 0, "unknown": 0, "known_games": 1, "score": 1}
    assert s["weighted_mean_engine_actual_expected_score"] == pytest.approx(.8)
    assert s["weighted_mean_expected_score_loss"] == pytest.approx(.2)


def test_unknown_and_partial_results_are_not_draws_and_empty_abstains():
    for g in [game(result="*"), game(status="partial")]:
        out = report([g], [decision()])["overall"]["actual_outcomes"]
        assert out["unknown"] == 1 and out["draws"] == 0 and out["score"] is None
    result = report([], [])
    assert result["status"] == "insufficient_data"
    assert result["overall"]["weighted_mistake_rate"] is None


def test_exact_duplicates_deduplicated_and_conflicts_fail():
    g, d, a, o = game(), decision(), assessment(), obs(1, True)
    result = report([g, g], [d, d], [a, a], [o, o])
    assert result["overall"]["opportunities"] == 1
    with pytest.raises(ValueError):
        report([g], [d, replace(d, actual_uci="a2a3")])
    with pytest.raises(ValueError):
        report([g], [d], [a, replace(a, mistake=False)])
    with pytest.raises(ValueError):
        report([g], [d], observations=[o, replace(o, truth=False)])
    with pytest.raises(ValueError):
        report([g, replace(g, revision_id="r2")], [d])

def test_failed_assessment_stays_in_denominator():
    a = assessment(status="error", mistake=None)
    result = report([game()], [decision()], [a], [obs(1, True)])
    summary = result["situations"][0]
    assert summary["opportunities"] == 1 and summary["unevaluated"] == 1
    assert summary["weighted_mistake_rate"] is None
    assert summary["evidence"][0]["missing_reason"] == "error"


def test_stale_evidence_and_invalid_sampling_fail():
    g, d, a = game(), decision(), assessment()
    with pytest.raises(ValueError):
        report([g], [d], [replace(a, ply=3)])
    with pytest.raises(ValueError):
        report([g], [d], [replace(a, actual={"uci": "a2a3"})])
    with pytest.raises(ValueError):
        report([g], [replace(d, actual_uci="a2a3")])
    with pytest.raises(ValueError, match="board turn"):
        report([g], [replace(decision(ply=2), actor=ACTOR, color="white")])
    with pytest.raises(ValueError, match="position differs"):
        report([g], [replace(d, before_fen=decision(ply=3).before_fen)])
    for p in [0, -1, 1.01, float("nan")]:
        with pytest.raises(ValueError):
            report([g], [d], [replace(a, selection_probability=p)])


def test_bootstrap_is_deterministic_and_preserves_game_clusters():
    gs = [game("r1"), game("r2", "0-1"), game("r3")]
    ds = [decision("r1"), decision("r1", 3), decision("r2"), decision("r3")]
    aa = [assessment("r1"), assessment("r1", 3), assessment("r2", mistake=False), assessment("r3")]
    ci = report(gs, ds, aa)["overall"]["mistake_rate_95ci_game_cluster_bootstrap"]
    assert ci == report(gs, ds, aa)["overall"]["mistake_rate_95ci_game_cluster_bootstrap"]
    assert ci["clusters"] == 3 and ci["reason"] is None


def test_bootstrap_requires_three_evaluated_clusters():
    games = [game(f"r{i}") for i in range(5)]
    decisions = [decision(f"r{i}") for i in range(5)]
    ci = report(games, decisions, [assessment("r0")])["overall"]["mistake_rate_95ci_game_cluster_bootstrap"]
    assert ci["clusters"] == 5 and ci["evaluated_clusters"] == 1
    assert ci["lower"] is None and ci["upper"] is None
    assert ci["reason"] == "fewer_than_three_evaluated_game_clusters"
