"""Player-balanced temporal transfer on top of a frozen, licensed recurrence model."""

from __future__ import annotations

from collections import Counter, defaultdict
from math import log1p
from random import Random
from statistics import fmean

import numpy as np
from scipy.optimize import minimize
from scipy.special import expit
from sklearn.feature_extraction import DictVectorizer

from .measurement import claims, fields, interval, per_user_brier, supported

ARMS = ("population", "personal_no_rating", "personal_rating")


def log_odds(weights, x):
    return weights["bias"] + sum(weights["terms"].get(k, 0) * v for k, v in x.items())


def design(r, arm, base, policy):
    personal = arm != "population"
    s = r["past"]
    n = s["paired_games"]
    topic = r["topic"]
    head = base["selected"] if personal and supported(s, policy, "past") else "A"
    offset = log_odds(base["arms"][head]["weights"], fields(r, head))
    if arm == "incumbent":
        return offset, {}
    x = {"intercept": 1.0, "topic:" + topic: 1.0}
    if arm != "personal_no_rating":
        rating = max(-3, min(3, (r["rating"] - 1650) / 400))
        x["rating"] = rating
        x["rating:" + topic] = rating
    if personal:
        w = n / (n + 5)
        excess = (s["contrast"] or 0) * w
        losses = (s["raw_rate"] or 0) * w
        x.update(
            support=w,
            excess=excess,
            losses=losses,
            positive=(s["positive_fraction"] or 0) * w,
            loss_games=s["loss_games"] / (n + 5),
            exposure=log1p(min(200, s["paired_known"])) / 5,
        )
        x["excess:" + topic] = excess
    return offset, x


def fit_heads(rows, arm, base, policy, grid):
    keep = [r for r in rows if r["y"] is not None]
    count = Counter(r["uid"] for r in keep)
    if not keep or {r["y"] for r in keep} != {0, 1}:
        raise ValueError("both recurrence outcomes required")
    off, x = zip(*(design(r, arm, base, policy) for r in keep))
    off = np.array(off)
    y = np.array([r["y"] for r in keep])
    wt = np.array([1 / count[r["uid"]] for r in keep])
    vec = DictVectorizer()
    xx = vec.fit_transform(x)
    result = {}
    for ridge in grid:

        def objective(w):
            z = off + xx @ w
            return np.dot(wt, np.logaddexp(0, z) - y * z) + ridge * np.dot(w, w) / 2, xx.T @ (
                wt * (expit(z) - y)
            ) + ridge * w

        opt = minimize(
            objective,
            np.zeros(xx.shape[1]),
            jac=True,
            method="L-BFGS-B",
            options={"ftol": 1e-12, "maxiter": 300},
        )
        if not opt.success:
            raise ValueError("recurrence fit failed: " + opt.message)
        result[ridge] = {
            "bias": 0.0,
            "terms": dict(zip(vec.get_feature_names_out(), opt.x.tolist(), strict=True)),
        }
    return result


def predict(r, arm, head, base, policy):
    offset, x = design(r, arm, base, policy)
    return float(expit(offset + (log_odds(head, x) if arm != "incumbent" else 0)))


def macro(rows, ps):
    per = per_user_brier(rows, ps)
    return fmean(per.values()) if per else None


def train(train_rows, cal_rows, base, policy, c):
    if {r["uid"] for r in train_rows} & {r["uid"] for r in cal_rows}:
        raise ValueError("shared calibration player")
    heads = {}
    grid = {}
    cal = {}
    for arm in ARMS:
        fitted = fit_heads(train_rows, arm, base, policy, c["ridge"])
        grid[arm] = {
            k: macro(cal_rows, [predict(r, arm, w, base, policy) for r in cal_rows])
            for k, w in fitted.items()
        }
        if any(v is None for v in grid[arm].values()):
            raise ValueError("no measurable calibration labels")
        k = min(fitted, key=lambda k: grid[arm][k])
        heads[arm] = dict(ridge=k, weights=fitted[k])
        cal[arm] = grid[arm][k]
    cal["incumbent"] = macro(cal_rows, [predict(r, "incumbent", None, base, policy) for r in cal_rows])
    winner = min(("incumbent", *ARMS[1:]), key=cal.__getitem__)
    return dict(selected=winner, heads=heads, calibration_brier=cal, grid=grid)


def report(rows, roster, model, base, policy, c):
    seed = c["seed"]
    win = model["selected"]
    arms = ("incumbent", *ARMS)
    ids = set(roster)
    probs = {
        a: [
            predict(r, a, None if a == "incumbent" else model["heads"][a]["weights"], base, policy)
            for r in rows
        ]
        for a in arms
    }
    expected = {(u, t) for u in ids for t in policy["topics"]}
    if len(rows) != len(expected) or {(r["uid"], r["topic"]) for r in rows} != expected:
        raise ValueError("incomplete test denominator")

    def describe(group):
        idx = [i for i, r in enumerate(rows) if r["uid"] in group]
        rr = [rows[i] for i in idx]
        by = {a: per_user_brier(rr, [probs[a][i] for i in idx]) for a in arms}
        primary = by[win]
        diffs = [v - by["incumbent"][u] for u, v in primary.items()]
        dp = [v - by["population"][u] for u, v in primary.items()]
        return dict(
            enrolled=len(group),
            returned=sum(roster[u]["future_games"] > 0 for u in group),
            scored=len(primary),
            known=sum(r["y"] is not None for r in rr),
            positive=sum(r["y"] == 1 for r in rr),
            unverified=sum(r["y"] is None for r in rr),
            brier={a: fmean(v.values()) if v else None for a, v in by.items()},
            delta_vs_incumbent=fmean(diffs) if diffs else None,
            ci95=interval(diffs, seed),
            delta_vs_population=fmean(dp) if dp else None,
            population_ci95=interval(dp, seed),
        )

    overall = describe(ids)
    strata = {}
    for band in ("<1500", "1500-1799", "1800+"):
        for act in ("0", "1-7", "8+", "unknown"):
            strata[band + " / " + act] = describe(
                {u for u in ids if roster[u]["band"] == band and roster[u]["activity"] == act}
            )
    bins = defaultdict(list)
    matched = defaultdict(list)
    for i, r in enumerate(rows):
        if r["y"] is not None:
            bins[r["topic"]].append(i)
            matched[r["topic"], roster[r["uid"]]["band"], roster[r["uid"]]["activity"]].append(i)
    rng = Random(seed)
    p = probs[win]
    null = []
    history_null = []
    head = None if win == "incumbent" else model["heads"][win]["weights"]
    for _ in range(199):
        perm = p.copy()
        history = p.copy()
        for inds in bins.values():
            v = [p[i] for i in inds]
            rng.shuffle(v)
            for i, pr in zip(inds, v, strict=True):
                perm[i] = pr
        for inds in matched.values():
            swapped = inds.copy()
            rng.shuffle(swapped)
            for i, j in zip(inds, swapped, strict=True):
                history[i] = predict({**rows[i], "past": rows[j]["past"]}, win, head, base, policy)
        null.append(macro(rows, perm))
        history_null.append(macro(rows, history))
    proposed = defaultdict(list)
    on_support = []
    for i, r in enumerate(rows):
        s = r["past"]
        if not supported(s, policy, "past"):
            continue
        on_support.append(i)
        if (
            s["contrast"] >= policy["effect"]
            and s["loss_games"] >= policy["loss_games"]
            and p[i] >= policy["min_score"]
        ):
            proposed[r["uid"]].append(i)
    calls = [
        i
        for ix in proposed.values()
        for i in sorted(ix, key=lambda i: (-p[i], rows[i]["topic"]))[: policy["top_k"]]
    ]
    shown = claims(rows, calls, seed)
    rr = [rows[i] for i in on_support]
    ci = overall["ci95"]
    bp = overall["brier"]
    precision = shown["precision_ci95"]
    null = fmean(null) if overall["scored"] else None
    history_null = fmean(history_null) if overall["scored"] else None
    topics = {}
    for t in policy["topics"]:
        ix = [i for i, r in enumerate(rows) if r["topic"] == t]
        sample = [rows[i] for i in ix]
        known = [r["y"] for r in sample if r["y"] is not None]
        watched = [i for i in calls if rows[i]["topic"] == t]
        topics[t] = dict(
            assessable_players=len(known),
            positive_players=sum(known),
            unverified=len(ix) - len(known),
            brier={a: macro(sample, [probs[a][i] for i in ix]) for a in arms},
            displayed=len(watched),
            reproduced=sum(rows[i]["y"] == 1 for i in watched),
            not_reproduced=sum(rows[i]["y"] == 0 for i in watched),
            unverified_display=sum(rows[i]["y"] is None for i in watched),
        )
    gates = dict(
        improved_incumbent=bool(ci and ci[1] < 0),
        beats_recent_population=bp[win] is not None and bp[win] < bp["population"],
        beats_shuffle=null is not None and bp[win] < null,
        all_six_strata=all(
            v["scored"] >= 10 and v["delta_vs_incumbent"] <= 0
            for k, v in strata.items()
            if k.split(" / ")[1] in ("1-7", "8+")
        ),
        verified_15=shown["verified_players"] >= 15,
        precision_lcb_70=bool(precision and precision[0] >= 0.70),
    )
    return dict(
        selected=win,
        overall=overall,
        strata=strata,
        topics=topics,
        incumbent_support=dict(
            cells=len(rr),
            known=sum(r["y"] is not None for r in rr),
            scored=len(per_user_brier(rr, [p[i] for i in on_support])),
            brier={a: macro(rr, [probs[a][i] for i in on_support]) for a in arms},
        ),
        mean_shuffled_brier=null,
        mean_matched_history_shuffle_brier=history_null,
        display=shown,
        gates=gates,
        research_gate=all(gates.values()),
        commercial_release=False,
    )


def onboarding(rows, people, model, base, policy, c, study):
    """Within-person paired history masking; does not simulate naturally low activity."""
    winner = model["selected"]
    head = None if winner == "incumbent" else model["heads"][winner]["weights"]
    cap_keys = [str(k) for k in study["caps"]]
    result = {}
    for band in ("all", "<1500", "1500-1799", "1800+"):
        rr = [r for r in rows if "masked" in r and (band == "all" or people[r["uid"]]["band"] == band)]
        if any(
            set(r["masked"]) != set(cap_keys) or people[r["uid"]]["past_games"] < study["min_full"]
            for r in rr
        ):
            raise ValueError("invalid masking panel")
        full = per_user_brier(rr, [predict(r, winner, head, base, policy) for r in rr])
        caps = {}
        for cap in cap_keys:
            scores = per_user_brier(
                rr, [predict({**r, "past": r["masked"][cap]}, winner, head, base, policy) for r in rr]
            )
            delta = [v - scores[u] for u, v in full.items()]
            caps[cap] = dict(
                brier=fmean(scores.values()) if scores else None,
                full_minus_masked=fmean(delta) if delta else None,
                ci95=interval(delta, c["seed"]),
            )
        result[band] = dict(
            players=len({r["uid"] for r in rr}),
            scored=len(full),
            known_cells=sum(r["y"] is not None for r in rr),
            caps=caps,
            full_brier=fmean(full.values()) if full else None,
            full_incumbent=macro(rr, [predict(r, "incumbent", None, base, policy) for r in rr]),
        )
    ratings = {
        a: per_user_brier(
            rows, [predict(r, a, model["heads"][a]["weights"], base, policy) for r in rows]
        )
        for a in ARMS[1:]
    }
    delta = [v - ratings["personal_no_rating"][u] for u, v in ratings["personal_rating"].items()]
    return dict(
        masked=result,
        rating_ablation=dict(
            players=len(delta),
            with_minus_without=fmean(delta) if delta else None,
            ci95=interval(delta, c["seed"]),
        ),
    )
