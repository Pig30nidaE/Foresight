import json
from pathlib import Path

import pytest

from experiments.player_analysis.transfer import design, fit_heads, onboarding, predict, report, train


def policy():
    return json.loads((Path(__file__).resolve().parents[1] / "protocol.json").read_text())[
        "label_policy"
    ]


def test_rating_transfer_learns_without_fabricating_history_or_dropped_labels():
    pol = policy()
    w = {"bias": 0.0, "terms": {}}
    base = {"selected": "C", "arms": {"A": {"weights": w}, "C": {"weights": w}}}
    s = dict(
        paired_games=0,
        paired_known=0,
        known_fraction=None,
        months=0,
        contrast=None,
        raw_rate=None,
        loss_games=0,
        positive_fraction=None,
    )
    rows = [
        dict(uid=str(i), topic="in_check", rating=1200 if i % 2 else 2100, past=s, y=i % 2)
        for i in range(32)
    ]
    more = [dict(r, y=None, rating=5000) for r in rows]
    p = "personal_rating"
    h = fit_heads(rows + more, p, base, pol, [1])[1]
    h0 = fit_heads(rows, "personal_no_rating", base, pol, [1])[1]
    assert predict(rows[1], p, h, base, pol) > 0.75 and predict(rows[0], p, h, base, pol) < 0.25
    assert predict(rows[1], "personal_no_rating", h0, base, pol) == pytest.approx(
        predict(rows[0], "personal_no_rating", h0, base, pol)
    )
    assert (
        h == fit_heads(rows, p, base, pol, [1])[1] and design(rows[0], "incumbent", base, pol)[0] == 0
    )
    model = {"selected": p, "heads": {p: {"weights": h}, "personal_no_rating": {"weights": h0}}}
    who = {
        r["uid"]: {"band": "<1500" if r["rating"] < 1500 else "1800+", "past_games": 8} for r in rows
    }
    masked = [dict(r, masked={"0": s}) for r in rows[:4]] + [
        dict(rows[4], masked={"0": s}, y=None),
        rows[5],
    ]
    check = onboarding(masked, who, model, base, pol, {"seed": 5}, {"caps": [0], "min_full": 8})
    assert (
        check["masked"]["all"]["scored"] == 4
        and check["masked"]["all"]["caps"]["0"]["full_minus_masked"] == 0
        and check["rating_ablation"]["players"] == 5
    )


def test_calibration_users_cannot_leak_into_training():
    with pytest.raises(ValueError, match="shared calibration player"):
        train([{"uid": "one"}], [{"uid": "one"}], {}, {}, {})


def test_substituting_another_player_cannot_satisfy_the_test_denominator():
    baseline = {"selected": "C", "arms": {"A": {"weights": {"bias": 0.0, "terms": {}}}}}
    head = {"weights": {"bias": 0.0, "terms": {}}}
    model = {
        "selected": "personal_no_rating",
        "heads": dict.fromkeys(("personal_rating", "personal_no_rating", "population"), head),
    }
    past = dict(
        paired_games=0,
        paired_known=0,
        known_fraction=None,
        months=0,
        contrast=None,
        raw_rate=None,
        loss_games=0,
        positive_fraction=None,
    )
    pol = {**policy(), "topics": ["one"]}
    with pytest.raises(ValueError, match="incomplete test denominator"):
        report(
            [dict(uid="replacement", past=past, topic="one", y=None, rating=1500)],
            {"enrolled": {}},
            model,
            baseline,
            pol,
            {"seed": 1},
        )
