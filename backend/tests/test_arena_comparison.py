import chess
import pytest
from pydantic import ValidationError

from app.features.arena.comparison import StudyRequest, build_games, summarize
from app.features.arena import opening_pool
from app.features.arena.opening_pool import popular_top30


def event(kind, ply=0, **data):
    return {"type": kind, "ply": ply, "data": data}


def match(white="a", black="b", result="1-0", status="completed", events=None):
    return {"white": white, "black": black, "start_fen": None, "moves": [],
            "events": (events or []) + [event("finished", status=status, result=result)]}


def test_study_games_swap_colors_and_position_calls():
    body = StudyRequest(white="a", black="b", mode="position", openings=[{"moves": ["e2e4"]}], max_calls=100)
    games = build_games(body)
    assert [(g["white"], g["black"], g["max_calls"]) for g in games] == [("a", "b", 2), ("b", "a", 2)]
    assert games[0]["moves"] == games[1]["moves"] == ["e2e4"]
    assert games[0]["start_fen"] == chess.STARTING_FEN
    with pytest.raises(ValidationError):
        StudyRequest(white="a", black="b", mode="paired", openings=[{"moves": ["e2e5"]}], max_calls=1)
    with pytest.raises(ValidationError):
        StudyRequest(white="a", black="b", mode="paired", openings=[{"moves": ["0000"]}], max_calls=1)
    with pytest.raises(ValidationError):
        StudyRequest(white="a", black="b", mode="paired", openings=[{"moves": [
            "f2f3", "e7e5", "g2g4", "d8h4", "e2e4"]}], max_calls=1)


@pytest.mark.parametrize(("opening", "private"), [
    ({"start_fen": "private-position"}, "private-position"),
    ({"moves": ["z9e4"]}, "z9"),
])
def test_invalid_openings_identify_the_field_without_echoing_input(opening, private):
    with pytest.raises(ValidationError) as caught:
        StudyRequest(white="a", black="b", mode="paired", openings=[opening], max_calls=1)
    error = caught.value.errors()[0]
    assert error["loc"] == ("openings", 0)
    assert error["msg"] and private not in error["msg"]


def test_position_variants_share_positions_and_reverse_trial_order():
    body = StudyRequest(white="a", black="b", mode="position", openings=[{}, {"moves": ["e2e4"]}],
                        prompt_variants=["baseline", "mixed"], max_calls=1)
    games = build_games(body)
    assert [(g["prompt_variant"], g["white"], g["moves"]) for g in games] == [
        (variant, white, moves)
        for moves, order in [([], ("baseline", "mixed")), (["e2e4"], ("mixed", "baseline"))]
        for variant in order for white in ("a", "b")
    ]
    assert all(g["max_calls"] == 1 for g in games)


def test_position_study_accepts_all_five_prompt_variants():
    variants = ["baseline", "uci", "mixed", "san", "visual"]
    body = StudyRequest(white="a", black="b", mode="position", openings=[{}],
                        prompt_variants=variants, max_calls=1)
    assert [game["prompt_variant"] for game in build_games(body)] == [
        variant for variant in variants for _ in range(2)
    ]


def test_paired_prompt_is_shared_when_colors_swap():
    games = build_games(StudyRequest(white="a", black="b", mode="paired", openings=[{}],
                                     prompt_variants=["mixed"], max_calls=80))
    assert [(g["white"], g["black"], g["prompt_variant"]) for g in games] == [
        ("a", "b", "mixed"), ("b", "a", "mixed")]


@pytest.mark.parametrize("mode,variants", [
    ("paired", ["baseline", "mixed"]), ("position", []), ("position", ["uci", "uci"]), ("position", ["unknown"]),
])
def test_no_duplicate_or_unfair_prompt_experiments(mode, variants):
    with pytest.raises(ValidationError):
        StudyRequest(white="a", black="b", mode=mode, openings=[{}], prompt_variants=variants, max_calls=1)


def test_variants_separate_provider_and_move_cost_including_retries_not_forced_moves():
    first = match(events=[
        event("attempt", 1, model="a", attempt=1, error="format", latency_ms=100, queue_ms=5,
              first_event_ms=10, usage={"output_tokens": 5, "estimated_cost_usd": .02}),
        event("attempt", 1, model="a", attempt=2, error=None, latency_ms=300, queue_ms=15,
              first_event_ms=20, first_content_ms=290, usage={"output_tokens": 15, "estimated_cost_usd": .03}),
        event("move", 1, model="a", provider_ms=400, move_ms=430),
        event("move", 3, model="a", forced=True, provider_ms=0, move_ms=1),
    ])
    second = match(events=[event("attempt", 1, model="a", attempt=1, error="provider_timeout", latency_ms=1100)])
    first["settings"] = {"prompt_variant": "uci"}
    second["settings"] = {"prompt_variant": "mixed"}
    groups = summarize("position", [first, second])["variants"]
    uci, mixed = groups["uci"]["a"], groups["mixed"]["a"]
    assert (uci["move_median_ms"], uci["move_p95_ms"], uci["move_samples"]) == (430, 430, 1)
    assert (uci["queue_median_ms"], uci["provider_median_ms"], uci["latency_median_ms"]) == (10, 400, 200)
    assert uci["first_event_median_ms"] == 15 and uci["first_content_median_ms"] == 290
    assert uci["estimated_cost_per_move"] == pytest.approx(.05)
    assert uci["effective_tokens_per_second"] == 50
    assert mixed["accepted_moves"] == 0 and mixed["move_median_ms"] is None
    assert mixed["latency_median_ms"] == 1100 and mixed["effective_tokens_per_second"] is None
    assert mixed["first_success_rate"] == 0 and mixed["estimated_cost_per_move"] is None


@pytest.fixture
def recorded_pool(monkeypatch, tmp_path):
    monkeypatch.setattr(opening_pool, "PUBLISHED_PATH", tmp_path / "popular_top30.json")
    opening_pool._continuations.cache_clear()
    yield popular_top30()
    opening_pool._continuations.cache_clear()


def test_popular_opening_pool_uses_observed_counts_and_ranks(recorded_pool):
    pool = recorded_pool
    assert len(pool) == 30
    assert (pool[0]["eco"], pool[0]["name"], pool[0]["games"], pool[0]["rank"]) == (
        "C20", "King's Pawn Game", 6336932, 1)
    assert (pool[-1]["eco"], pool[-1]["name"], pool[-1]["games"], pool[-1]["rank"]) == (
        "D10", "Slav Defense", 304982, 30)
    assert pool[0]["since"] == "2026-03-01" and pool[0]["until"] == "2026-03-31"


def test_draw_only_needs_the_selected_root_and_reuses_it(recorded_pool, monkeypatch):
    # The book has no lines for the other 29 roots. The same ECO reached
    # via a different move order must not enlarge the draw.
    def book():
        return [
            {"eco": "D10", "name": "Slav", "pgn": "1. d4 d5 2. c4 c6 3. Nc3 Nf6"},
            {"eco": "D10", "name": "Transposition", "pgn": "1. d4 c6 2. c4 d5 3. Nc3 Nf6"},
        ]

    monkeypatch.setattr(opening_pool.opening_db, "cached_rows", book)
    monkeypatch.setattr(opening_pool.random, "choice", lambda options: options[-1])
    moves, draw = opening_pool.draw_opening()
    assert moves == ["d2d4", "d7d5", "c2c4", "c7c6", "b1c3", "g8f6"]
    assert draw["rank"] == 30 and draw["line"] == {"name": "Slav", "eco": "D10"}
    monkeypatch.setattr(opening_pool.opening_db, "cached_rows", lambda: pytest.fail("book was read again"))
    assert opening_pool.draw_opening() == (moves, draw)


def test_each_rank_has_playable_eco_continuations(recorded_pool):
    for opening in recorded_pool:
        root = opening["moves"]
        lines = opening_pool._continuations(tuple(root))
        assert len(lines) >= 2, opening["name"]
        for line in lines:
            board = chess.Board()
            moves = [board.push_san(san).uci() for san in line["san"]]
            assert moves[:len(root)] == root and max(5, len(root) + 2) <= len(moves) <= 16
            assert not board.is_game_over(claim_draw=True)


def test_popular_study_draws_once_and_shares_opening(monkeypatch, recorded_pool):
    pool = recorded_pool
    choices = iter([29, 0])
    monkeypatch.setattr(opening_pool.random, "choice", lambda options: options[next(choices)])
    games = build_games(StudyRequest(white="a", black="b", mode="paired",
                                     opening_source="popular_top30", max_calls=5))
    line = opening_pool._continuations(tuple(pool[29]["moves"]))[0]
    board = chess.Board()
    expected = [board.push_san(san).uci() for san in line["san"]]
    assert [(g["white"], g["black"]) for g in games] == [("a", "b"), ("b", "a")]
    assert games[0]["start_fen"] == games[1]["start_fen"] == chess.STARTING_FEN
    assert games[0]["moves"] == games[1]["moves"] == expected
    assert games[0]["opening_draw"] == games[1]["opening_draw"]
    assert games[0]["opening_draw"]["name"] == pool[29]["name"]
    assert games[0]["opening_draw"]["line"] == {"name": line["name"], "eco": line["eco"]}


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


def test_resignation_is_not_a_legal_first_move_but_usage_and_result_count():
    events = [
        event("attempt", 1, model="a", attempt=1, error=None, resigned=True, latency_ms=100,
              usage={"input_tokens": 5, "output_tokens": 2, "cost_usd": .01}),
        event("finished", status="completed", result="0-1", reason="resignation", resigned_color="white"),
    ]
    game = {"white": "a", "black": "b", "start_fen": None, "moves": [], "events": events}
    stats = summarize("paired", [game])["models"]
    a = stats["a"]
    assert a["attempts"] == 1 and a["first_attempts"] == a["legal_first_attempts"] == 0
    assert a["first_success_rate"] is None and a["accepted_moves"] == 0
    assert a["tokens"]["input_tokens"] == 5 and a["cost"] == .01
    assert a["losses"] == 1 and stats["b"]["wins"] == 1 and a["rule_forfeits"] == 0


def test_retry_resignation_keeps_retry_usage_without_legal_move():
    events = [
        event("attempt", 1, model="a", attempt=1, error="format",
              usage={"input_tokens": 2, "output_tokens": 1, "estimated_cost_usd": .01}),
        event("attempt", 1, model="a", attempt=2, error=None, resigned=True,
              usage={"input_tokens": 3, "output_tokens": 2, "estimated_cost_usd": .02}),
        event("finished", status="completed", result="0-1", reason="resignation", resigned_color="white"),
    ]
    game = {"white": "a", "black": "b", "start_fen": None, "moves": [], "events": events}
    a = summarize("paired", [game])["models"]["a"]
    assert (a["first_attempts"], a["legal_first_attempts"], a["retries"], a["accepted_moves"]) == (1, 0, 1, 0)
    assert a["first_attempt_errors"]["format"] == 1
    assert a["retry_tokens"] == {"input_tokens": 3, "output_tokens": 2}
    assert a["retry_estimated_cost"] == .02 and a["estimated_cost"] == pytest.approx(.03)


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
    assert a["tokens"] == {"input_tokens": 3, "output_tokens": None, "reasoning_tokens": None,
                           "cached_input_tokens": None, "cache_write_input_tokens": None}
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


def test_first_call_output_limit_retry_and_interrupted_turn_are_counted():
    usage = {"input_tokens": 10, "output_tokens": 4, "reasoning_tokens": 2,
             "cached_input_tokens": 3, "cache_write_input_tokens": 1, "estimated_cost_usd": .01}
    events = [
        event("turn", 1, model="a", attempt=1),
        event("attempt", 1, model="a", attempt=1, answer_number=None, error="provider_output_limit", usage=usage),
        event("turn", 1, model="a", attempt=2),
        event("attempt", 1, model="a", attempt=2, answer_number=1, error=None, usage=usage),
        event("move", 1, model="a", forced=False),
        event("move", 3, model="a", forced=True),
        event("review", 3, stage="final", forced=False, accuracy=100, expected_loss=0),
        event("turn", 5, model="a", attempt=1),
    ]
    a = summarize("position", [match(status="interrupted", result="*", events=events)])["models"]["a"]
    assert (a["attempts"], a["first_attempts"], a["legal_first_attempts"]) == (3, 2, 0)
    assert a["first_success_rate"] == 0
    assert (a["retries"], a["output_limit_failures"], a["interrupted_turns"]) == (1, 1, 1)
    assert a["accepted_moves"] == 1 and a["calls_per_move"] == 3
    assert a["tokens"]["cached_input_tokens"] is None and a["estimated_cost_per_move"] is None
    assert a["retry_tokens"] == {"input_tokens": 10, "output_tokens": 4}
    assert a["retry_estimated_cost"] == .01
    assert a["accuracy"] is None


def test_paired_costs_exclude_incomplete_pairs_and_completed_game_costs_exclude_incomplete_games():
    usage = {"input_tokens": 1, "output_tokens": 2, "reasoning_tokens": 0,
             "cached_input_tokens": 1, "cache_write_input_tokens": 0,
             "cost_usd": .02, "estimated_cost_usd": .03}
    events = [event("attempt", 1, model="a", attempt=1, error=None, usage=usage),
              event("move", 1, model="a", forced=False)]
    games = [match(events=events), match("b", "a", "0-1", events=events),
             match(status="limit", result="*", events=[event("turn", 1, model="a", attempt=1)])]
    stats = summarize("paired", games)
    a = stats["models"]["a"]
    assert (a["completed_games"], a["games"], a["completion_rate"]) == (2, 3, 2 / 3)
    assert a["cost"] is None and a["cost_per_move"] is None
    assert a["cost_per_completed_game"] == .02
    assert stats["paired_opening_cost"] == .04
    assert stats["paired_opening_estimated_cost"] == .06
    assert stats["paired_score_ci"]["samples"] == 1


def test_unknown_pair_cost_is_not_treated_as_zero():
    events = [event("attempt", 1, model="a", attempt=1, error=None, usage={})]
    stats = summarize("paired", [match(events=events), match("b", "a", "0-1")])
    assert stats["paired_opening_cost"] is None
    assert stats["paired_opening_estimated_cost"] is None
    assert stats["models"]["a"]["cost_per_completed_game"] is None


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
