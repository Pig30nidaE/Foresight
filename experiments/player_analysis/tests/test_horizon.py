from types import SimpleNamespace

import pytest

from experiments.player_analysis.horizon import compare, endpoints


def test_unavailable_month_is_not_negative_or_replaced_by_observed_games():
    months = ["October", "November", "December"]
    policy = dict(
        topics=["in_check"],
        future_games=3,
        future_known=3,
        min_known_fraction=0.5,
        effect=0.05,
        loss_games=2,
    )

    def game(n, m):
        moves = [
            SimpleNamespace(position=None, quality=q, broad=tags, band="balanced")
            for q, tags in [(1, ["tag:in_check", "action:quiet"]), (0, ["action:quiet"])]
        ]
        return SimpleNamespace(
            gid=str(n), uid="u", month=m, control=(600, 0), moves=moves, side="white"
        )

    games = [game(0, months[0]), game(1, months[1]), game(2, months[2])]
    ratings = {("u", g.gid): 1500 for g in games}
    ref = {"bias": 0.0, "terms": {}}
    all_available = dict.fromkeys(months, "available")
    complete = endpoints(games, ratings, all_available, months, ref, policy)
    assert complete["October"]["labels"]["in_check"] is None
    assert (
        complete["December"]["labels"]["in_check"] == 1 and complete["December"]["observed_games"] == 3
    )
    missing = endpoints(
        [games[0], games[2]], ratings, {**all_available, "November": "unavailable"}, months, ref, policy
    )
    assert missing["December"] == {
        "available": False,
        "labels": {"in_check": None},
        "observed_games": 2,
    }


def test_cohort_coverage_and_paired_scores_use_people_not_decision_counts():
    people = {u: {"band": "<1500"} for u in "abc"}
    topics = ["p", "q"]
    arms = {"incumbent": 0.25, "population": 0.50, "personal": 0.75}
    forecasts = {u: dict(probabilities=dict.fromkeys(topics, arms), proposed=[]) for u in people}

    def windows(y, z):
        return {
            m: dict(
                available=True,
                observed_games=int(any(v is not None for v in labels)),
                labels=dict(zip(topics, labels)),
            )
            for m, labels in [("short", y), ("long", z)]
        }

    obs = {
        "a": windows((1, None), (0, 1)),
        "b": windows((None, None), (1, None)),
        "c": windows((None, None), (None, None)),
    }
    r = compare(people, forecasts, obs, ["short", "long"], "personal", 1, 10)
    lo = r["overall"]
    assert lo["players_gained"] == 1 and lo["positive_to_negative"] == 1 and lo["common_cells"] == 1
    long = lo["windows"]["long"]
    assert (long["enrolled"], long["assessed"], long["unverified"]) == (3, 2, 3)
    assert long["brier"]["personal"] == pytest.approx((((0.75**2 + 0.25**2) / 2) + 0.25**2) / 2)
    assert (
        r["bands"]["1800+"]["windows"]["long"]["brier"]["personal"] is None
        and not r["minimum_coverage_met"]
    )
