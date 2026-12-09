"""Within-game recurrence labels and player-balanced scoring; no data acquisition."""

from collections import defaultdict
from math import exp
from random import Random
from statistics import fmean


def score(weights, x):
    z = weights["bias"] + sum(weights["terms"].get(k, 0) * v for k, v in x.items())
    return 1 / (1 + exp(-z))


def reference_x(g, m, rating):
    band = "unknown" if rating is None else str(int(rating) // 200)
    base, inc = g.control
    return dict.fromkeys(
        (
            *m.broad,
            "band:" + m.band,
            "prior_rating:" + band,
            "side:" + g.side,
            f"control:{base:g}+{inc:g}",
        ),
        1,
    )


def eligibility(m):
    tags = {k[4:] for k in m.broad if k.startswith("tag:")}
    unknown = {k[8:] for k in m.broad if k.startswith("unknown:")}
    actions = next(k[7:] for k in m.broad if k.startswith("action:")).split(",")
    return tags, unknown, actions


def member(spec, state):
    tag, _, action = spec.partition(":")
    present, unknown, actions = state
    if tag in unknown or (action and action not in actions):
        return None
    return tag in present


def summarize(games, ref, ratings, topics, skip_positions=frozenset()):
    # Per-game contrasts prevent long games and repeated moves from acting as independent trials.
    rows = {
        t: {
            "exposures": 0,
            "known": 0,
            "paired_known": 0,
            "losses": 0,
            "loss_games": 0,
            "diffs": [],
            "months": set(),
        }
        for t in topics
    }
    for g in games:
        obs = []
        for m in g.moves:
            if m.position is not None and m.position in skip_positions:
                continue
            residual = (
                None
                if m.quality is None
                else m.quality - score(ref, reference_x(g, m, ratings[g.uid, g.gid]))
            )
            obs.append((eligibility(m), m.quality, residual))
        for topic in topics:
            cell = rows[topic]
            inside = []
            outside = []
            costs = 0
            for state, q, r in obs:
                included = member(topic, state)
                if included is True:
                    cell["exposures"] += 1
                    if r is not None:
                        inside.append(r)
                        costs += q
                elif included is False and r is not None:
                    outside.append(r)
            cell["known"] += len(inside)
            if inside and outside:
                cell["diffs"].append(fmean(inside) - fmean(outside))
                cell["paired_known"] += len(inside)
                cell["losses"] += costs
                cell["loss_games"] += int(costs > 0)
                if g.month:
                    cell["months"].add(g.month)
    for cell in rows.values():
        diffs = cell.pop("diffs")
        n = len(diffs)
        cell.update(
            paired_games=n,
            months=len(cell["months"]),
            contrast=fmean(diffs) if n else None,
            positive_fraction=sum(v > 0 for v in diffs) / n if n else None,
            raw_rate=cell["losses"] / cell["paired_known"] if n else None,
            known_fraction=cell["known"] / cell["exposures"] if cell["exposures"] else None,
        )
    return rows


def supported(s, config, part):
    return (
        s["paired_games"] >= config[part + "_games"]
        and s["paired_known"] >= config[part + "_known"]
        and s["known_fraction"] is not None
        and s["known_fraction"] >= config["min_known_fraction"]
        and (part != "past" or s["months"] >= config["past_months"])
    )


def label(s, config):
    if not supported(s, config, "future"):
        return None
    return int(s["contrast"] >= config["effect"] and s["loss_games"] >= config["loss_games"])


def fields(row, arm):
    out = {"topic:" + row["topic"]: 1}
    s = row["past"]
    n = s["paired_games"]
    if arm != "A":
        out["observed_loss_rate"] = s["raw_rate"]
    if arm == "C":
        out.update(
            shrunken_contrast=s["contrast"] * n / (n + 5),
            positive_fraction=s["positive_fraction"],
            cost_game_fraction=s["loss_games"] / n,
            support=n / (n + 10),
            known_fraction=s["known_fraction"],
        )
    return out


def per_user_brier(rows, predictions, target="y"):
    scores = defaultdict(list)
    for r, p in zip(rows, predictions, strict=True):
        if r[target] is not None:
            scores[r["uid"]].append((r[target] - p) ** 2)
    return {u: fmean(v) for u, v in scores.items()}


def interval(values, seed):
    if not values:
        return None
    rng = Random(seed)
    n = len(values)
    rep = sorted(fmean(rng.choices(values, k=n)) for _ in range(2000))
    return [rep[49], rep[1949]]


def claims(rows, indices, seed, target="y"):
    by = defaultdict(list)
    known = []
    for i in indices:
        r = rows[i]
        y = r[target]
        if y is not None:
            known.append(y)
            by[r["uid"]].append(y)
    means = [fmean(v) for v in by.values()]
    positives = sum(r[target] == 1 for r in rows)
    return {
        "proposed": len(indices),
        "players_with_proposals": len({rows[i]["uid"] for i in indices}),
        "verified_players": len(by),
        "reproduced": sum(known),
        "not_reproduced": len(known) - sum(known),
        "unverified": len(indices) - len(known),
        "user_macro_precision": fmean(means) if means else None,
        "precision_ci95": interval(means, seed),
        "operational_recall": sum(known) / positives if positives else None,
    }
