"""Compare two nested observation windows using predictions frozen at the same origin."""

from collections import Counter
from statistics import fmean

from .measurement import interval, label, summarize

BANDS = ("<1500", "1500-1799", "1800+")


def endpoints(games, ratings, avail, months, ref, policy):
    result = {}
    for i, month in enumerate(months):
        if month not in (months[0], months[-1]):
            continue
        window = months[: i + 1]
        subset = [g for g in games if g.month in window]
        complete = all(avail[m] == "available" for m in window)
        stats = summarize(subset, ref, ratings, policy["topics"]) if complete else {}
        result[month] = dict(
            available=complete,
            observed_games=len(subset),
            labels={t: label(stats[t], policy) if complete else None for t in policy["topics"]},
        )
    return result


def compare(roster, forecasts, outcomes, months, selected, seed, minimum):
    def group(users):
        windows = {}
        measured = []
        cells = []
        for month in months:
            errors = {arm: [] for arm in ("incumbent", "population", selected)}
            returned = 0
            available = 0
            total_games = 0
            values = {}
            players = set()
            proposed = Counter()
            for u in users:
                e = outcomes[u][month]
                ps = forecasts[u]["probabilities"]
                ys = e["labels"]
                available += e["available"]
                returned += e["observed_games"] > 0
                total_games += e["observed_games"]
                for t in forecasts[u]["proposed"]:
                    proposed[{None: "unverified", 1: "reproduced", 0: "not_reproduced"}[ys[t]]] += 1
                known = {t: y for t, y in ys.items() if y is not None}
                if known:
                    players.add(u)
                    values.update({(u, t): y for t, y in known.items()})
                    for arm, err in errors.items():
                        err.append(fmean((ps[t][arm] - y) ** 2 for t, y in known.items()))
            delta = [p - b for p, b in zip(errors[selected], errors["population"], strict=True)]
            windows[month] = dict(
                enrolled=len(users),
                available=available,
                observed_returned=returned,
                observed_games=total_games,
                assessed=len(players),
                known=len(values),
                positive=sum(values.values()),
                unverified=sum(len(outcomes[u][month]["labels"]) for u in users) - len(values),
                brier={a: fmean(x) if x else None for a, x in errors.items()},
                delta_vs_population=fmean(delta) if delta else None,
                paired_ci95=interval(delta, seed),
                proposed=sum(proposed.values()),
                display_outcomes=dict(proposed),
            )
            measured.append(players)
            cells.append(values)
        a, b = measured
        x, y = cells
        both = x.keys() & y.keys()
        return dict(
            windows=windows,
            players_gained=len(b - a),
            players_lost=len(a - b),
            common_players=len(a & b),
            common_cells=len(both),
            cells_gained=len(y.keys() - x.keys()),
            cells_lost=len(x.keys() - y.keys()),
            positive_to_negative=sum(x[k] == 1 and y[k] == 0 for k in both),
            negative_to_positive=sum(x[k] == 0 and y[k] == 1 for k in both),
        )

    all_users = sorted(roster)
    bands = {b: group([u for u in all_users if roster[u]["band"] == b]) for b in BANDS}
    return dict(
        overall=group(all_users),
        bands=bands,
        minimum_coverage_met=all(
            s["windows"][months[-1]]["assessed"] >= minimum for s in bands.values()
        ),
        commercial_release=False,
    )
