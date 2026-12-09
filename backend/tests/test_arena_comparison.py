import chess
import json
import pytest
from pydantic import ValidationError

from app.features.arena.comparison import StudyRequest, build_games, summarize
from app.features.arena import comparison, opening_pool
from app.features.arena.opening_pool import popular_top30


def event(kind, ply=0, **data):
    return {"type": kind, "ply": ply, "data": data}


def match(white="a", black="b", result="1-0", status="completed", events=None):
    return {"white": white, "black": black, "start_fen": None, "moves": [],
            "events": (events or []) + [event("finished", status=status, result=result)]}


def test_study_games_swap_colors_and_position_calls():
    body = StudyRequest(white="a", black="b", mode="position", openings=[{"moves": ["e2e4"]}], max_calls=100)
    games = build_games(body)
    assert [(g["white"], g["black"], g["max_calls"]) for g in games] == [("a", "b", 1), ("b", "a", 1)]
    assert games[0]["moves"] == games[1]["moves"] == ["e2e4"]
    assert games[0]["start_fen"] == chess.STARTING_FEN
    with pytest.raises(ValidationError):
        StudyRequest(white="a", black="b", mode="paired", openings=[{"moves": ["e2e5"]}], max_calls=1)
    with pytest.raises(ValidationError):
        StudyRequest(white="a", black="b", mode="paired", openings=[{"moves": ["0000"]}], max_calls=1)
    with pytest.raises(ValidationError):
        StudyRequest(white="a", black="b", mode="paired", openings=[{"moves": [
            "f2f3", "e7e5", "g2g4", "d8h4", "e2e4"]}], max_calls=1)


def test_popular_opening_pool_uses_observed_counts_and_ranks():
    pool = popular_top30()
    assert len(pool) == 30
    assert (pool[0]["eco"], pool[0]["name"], pool[0]["games"], pool[0]["rank"]) == (
        "C20", "King's Pawn Game", 6336932, 1)
    assert (pool[-1]["eco"], pool[-1]["name"], pool[-1]["games"], pool[-1]["rank"]) == (
        "D10", "Slav Defense", 304982, 30)
    assert pool[0]["since"] == "2026-03-01" and pool[0]["until"] == "2026-03-31"


def test_pool_deduplicates_repeated_bucket_position(monkeypatch, tmp_path):
    expected = popular_top30()
    snapshot = json.loads(opening_pool._SNAPSHOT.read_text(encoding="utf-8"))
    bucket = snapshot["rolling_openings"]["1800|blitz"]
    bucket["duplicate"] = dict(next(record for record in bucket.values() if record["eco"] == "C20"))
    path = tmp_path / "snapshot.json"
    path.write_text(json.dumps(snapshot), encoding="utf-8")
    monkeypatch.setattr(opening_pool, "_SNAPSHOT", path)
    assert popular_top30() == expected


def test_popular_study_draws_once_and_shares_opening(monkeypatch):
    pool = popular_top30()
    draws = []
    def choose(options):
        draws.append(options)
        return options[29]
    monkeypatch.setattr(comparison.random, "choice", choose)
    games = build_games(StudyRequest(white="a", black="b", mode="paired",
                                     opening_source="popular_top30", max_calls=5))
    assert len(draws) == 1 and draws[0] == pool
    assert [(g["white"], g["black"]) for g in games] == [("a", "b"), ("b", "a")]
    assert games[0]["start_fen"] == games[1]["start_fen"] == chess.STARTING_FEN
    assert games[0]["moves"] == games[1]["moves"] == pool[29]["moves"]
    assert games[0]["opening_draw"] == games[1]["opening_draw"] == {
        key: pool[29][key] for key in ("name", "eco", "games", "rank", "since", "until")}


@pytest.mark.parametrize("extra", [
    {"mode": "position", "opening_source": "popular_top30"},
    {"mode": "paired", "opening_source": "popular_top30", "openings": []},
    {"mode": "paired", "opening_source": "popular_top30", "openings": None},
    {"mode": "paired", "opening_source": None},
    {"mode": "paired", "opening_source": "unknown"},
    {"mode": "paired"},
])
def test_study_rejects_invalid_opening_source(extra):
    with pytest.raises(ValidationError):
        StudyRequest(white="a", black="b", max_calls=1, **extra)


def test_pair_interval_excludes_incomplete_or_mismatched_pairs():
    games = [match(), match("b", "a", "0-1"),
             match(), match("b", "a", "*", "limit")]
    stats = summarize("paired", games)
    assert stats["models"]["a"]["wins"] == 3
    assert stats["paired_score_ci"]["samples"] == 1
    assert stats["paired_score_ci"]["low"] is None
    games[1]["moves"] = ["e2e4"]
    assert summarize("paired", games)["paired_score_ci"]["samples"] == 0


def test_position_metrics_ignore_limit_results_for_game_score_and_forced_reviews():
    events = [event("attempt", 1, model="a", attempt=1, error="illegal", latency_ms=100,
                    usage={"input_tokens": 10, "output_tokens": 2, "reasoning_tokens": 1}),
              event("attempt", 1, model="a", attempt=2, error=None, latency_ms=200,
                    usage={"input_tokens": 5, "output_tokens": 3, "reasoning_tokens": 0}),
              event("move", 1, model="a"),
              event("review", 1, stage="preview", forced=False, accuracy=1, expected_loss=1),
              event("review", 1, stage="final", forced=True, accuracy=0, expected_loss=1)]
    stats = summarize("position", [match(result="*", status="limit", events=events)])
    a = stats["models"]["a"]
    assert a["first_attempts"] == 1 and a["first_attempt_errors"]["illegal"] == 1
    assert a["legal_first_attempts"] == 0 and a["latency_median_ms"] == 150
    assert a["tokens"]["input_tokens"] == 15 and a["cost"] is None
    assert a["accuracy"] is None and a["expected_loss"] is None
    assert a["score"] is None and a["draws"] == 0 and stats["paired_score_ci"] is None


def test_partial_usage_and_final_review():
    events = [event("attempt", 1, model="a", attempt=1, error=None, usage={"input_tokens": 3}),
              event("move", 1, model="a"),
              event("review", 1, stage="final", forced=False, accuracy=75, expected_loss=.25)]
    a = summarize("position", [match(events=events)])["models"]["a"]
    assert a["tokens"] == {"input_tokens": 3, "output_tokens": None, "reasoning_tokens": None}
    assert a["latency_p95_ms"] is None and a["cost"] is None
    assert a["accuracy"] == 75 and a["large_mistakes"] == 1


def test_paired_interval_is_reproducible_and_groups_games():
    games = [match(), match("b", "a", "0-1"),
             match(result="0-1"), match("b", "a", "1-0")]
    first = summarize("paired", games)["paired_score_ci"]
    assert first == summarize("paired", games)["paired_score_ci"]
    assert first["samples"] == 2 and first["method"] == "opening_bootstrap_95"
    assert first["low"] == 0 and first["high"] == 1


def test_cost_requires_every_attempt_to_have_explicit_cost():
    attempt = event("attempt", 1, model="a", attempt=1, error=None,
                    usage={"input_tokens": 1, "output_tokens": 2, "reasoning_tokens": 0, "cost_usd": .01})
    missing = event("attempt", 2, model="a", attempt=1, error=None, usage={})
    assert summarize("position", [match(events=[attempt])])["models"]["a"]["cost"] == .01
    assert summarize("position", [match(events=[attempt, missing])])["models"]["a"]["cost"] is None


def test_interrupted_turn_invalidates_all_usage_totals_for_its_model():
    usage = {"input_tokens": 5, "output_tokens": 2, "reasoning_tokens": 1,
             "cost_usd": .02, "estimated_cost_usd": .03}
    events = [event("turn", 1, model="a", attempt=1),
              event("attempt", 1, model="a", attempt=1, error=None, usage=usage),
              event("turn", 3, model="a", attempt=1)]
    a = summarize("paired", [match(result="*", status="interrupted", events=events)])["models"]["a"]
    assert all(value is None for value in a["tokens"].values())
    assert a["cost"] is None and a["estimated_cost"] is None


def test_estimate_forfeit_and_large_mistake_rate():
    events = [event("turn", 1, model="a", attempt=1),
              event("attempt", 1, model="a", attempt=1, error=None,
                    usage={"input_tokens": 5, "output_tokens": 2, "reasoning_tokens": 1,
                           "estimated_cost_usd": .03}),
              event("move", 1, model="a"),
              event("review", 1, stage="final", forced=False, accuracy=60, expected_loss=.3)]
    game = match(result="0-1", events=events)
    game["events"][-1]["data"]["reason"] = "invalid_move"
    stats = summarize("paired", [game])["models"]
    assert stats["a"]["estimated_cost"] == .03 and stats["a"]["cost"] is None
    assert stats["a"]["large_mistake_rate"] == 1 and stats["a"]["rule_forfeits"] == 1
    assert stats["b"]["rule_forfeits"] == 0


def test_retried_invalid_answers_count_as_one_first_attempt_without_loss():
    events = [
        event("turn", 1, model="a", attempt=1),
        event("attempt", 1, model="a", attempt=1, answer_number=1, error="format", usage={}),
        event("turn", 1, model="a", attempt=2),
        event("attempt", 1, model="a", attempt=2, answer_number=2, error="illegal", usage={}),
        event("turn", 1, model="a", attempt=3),
        event("attempt", 1, model="a", attempt=3, answer_number=3, error=None, usage={}),
    ]
    stats = summarize("paired", [match(result="*", status="limit", events=events)])["models"]["a"]
    assert stats["attempts"] == 3 and stats["first_attempts"] == 1
    assert stats["first_attempt_errors"] == {"format": 1, "illegal": 0}
    assert stats["legal_first_attempts"] == 0 and stats["rule_forfeits"] == 0
    assert stats["wins"] == stats["losses"] == stats["draws"] == 0


def test_time_results_are_a_subset_not_provider_failures_or_extra_games():
    outcomes = [("a", "b", "0-1", "time_forfeit"), ("b", "a", "0-1", "checkmate"),
                ("a", "b", "1/2-1/2", "time_insufficient_material"), ("b", "a", "*", "provider_timeout")]
    games = []
    for white, black, result, reason in outcomes:
        game = match(white, black, result, "interrupted" if result == "*" else "completed")
        game["events"][-1]["data"]["reason"] = reason
        games.append(game)
    totals = summarize("paired", games)["models"]
    assert [(totals[m]["wins"], totals[m]["draws"], totals[m]["losses"]) for m in ("a", "b")] == [(1, 1, 1)] * 2
    assert [(totals[m]["time_wins"], totals[m]["time_draws"], totals[m]["time_losses"])
            for m in ("a", "b")] == [(0, 1, 1), (1, 1, 0)]
