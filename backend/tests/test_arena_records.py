from app.features.arena import records


def game(white, black, result, status="completed", reason="checkmate", at="2026-12-17T00:00:00+00:00",
         white_stats=None, black_stats=None):
    return {"id": f"{white}{black}{at}", "white": white, "black": black, "status": status, "result": result,
            "reason": reason, "ended_at": at, "timed": True, "opening": None, "plies": 10,
            "stats": {"white": white_stats or {}, "black": black_stats or {}}}


GAMES = [
    game("a", "b", "1-0", white_stats={"reviewed": 2, "accuracy": 190.0, "mistakes": 1, "timed_moves": 2, "move_ms": 3000}),
    game("b", "a", "1-0", reason="time_forfeit", at="2026-12-18T00:00:00+00:00",
         black_stats={"reviewed": 8, "accuracy": 400.0, "output_tokens": 70}),
    game("a", "c", "1/2-1/2", reason="stalemate"),
    game("c", "a", "0-1", reason="invalid_move"),
    game("a", "c", "*", status="interrupted", reason="operator_cancelled", white_stats={"reviewed": 1, "accuracy": 0.0}),
]


def test_overview_scores_both_sides_and_keeps_void_games_apart():
    rows = {row["model"]: row for row in records.overview(GAMES)}
    assert [row["model"] for row in records.overview(GAMES)] == ["a", "b", "c"]
    a = rows["a"]
    assert (a["games"], a["wins"], a["draws"], a["losses"], a["void"]) == (4, 2, 1, 1, 1)
    assert (a["time_losses"], a["rule_losses"], rows["c"]["rule_losses"]) == (1, 0, 1)
    # Averaged over moves, not games, and without the void game.
    assert (a["accuracy"], a["average_move_ms"], a["mistakes"], a["output_tokens"]) == (59.0, 1500, 1, 70)
    assert rows["c"]["accuracy"] is None and rows["c"]["average_move_ms"] is None


def test_detail_splits_by_colour_and_opponent_and_lists_newest_first():
    found = records.detail(GAMES, "a")
    assert (found["white"]["wins"], found["white"]["draws"], found["black"]["wins"], found["black"]["losses"]) == (1, 1, 1, 1)
    assert [(row["model"], row["wins"], row["draws"], row["losses"], row["void"]) for row in found["opponents"]] == [
        ("b", 1, 0, 1, 0), ("c", 1, 1, 0, 1)]
    assert len(found["matches"]) == 4
    assert (found["matches"][0]["opponent"], found["matches"][0]["color"], found["matches"][0]["outcome"]) == ("b", "black", "loss")


def test_unknown_model_has_an_empty_record():
    found = records.detail(GAMES, "nobody")
    assert found["total"]["games"] == 0 and found["matches"] == found["opponents"] == []
