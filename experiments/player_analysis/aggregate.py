"""Report aggregate horizon metrics from an authorized local panel. No network or fitting."""

import argparse
import gzip
import json
from pathlib import Path

from .horizon import BANDS, compare


def index_rows(path, field=None):
    open_file = gzip.open if path.suffix == ".gz" else open
    rows = {}
    with open_file(path, "rt", encoding="utf-8") as handle:
        for line in handle:
            if not line.strip():
                continue
            row = json.loads(line)
            uid = row["uid"]
            if uid in rows:
                raise ValueError("duplicate player record")
            rows[uid] = row if field is None else row[field]
    return rows


def evaluate(roster, forecasts, outcomes, short, long, arm, protocol):
    if roster.keys() != forecasts.keys() or roster.keys() != outcomes.keys():
        raise ValueError("both endpoints must retain the frozen roster, including nonreturns")
    if short >= long:
        raise ValueError("expected two distinct, ordered YYYY-MM endpoints")
    topics = set(protocol["label_policy"]["topics"])
    for u, player in roster.items():
        if player["band"] not in BANDS or set(forecasts[u]["probabilities"]) != topics:
            raise ValueError("rating band or frozen topic panel mismatch")
        for endpoint in (short, long):
            obs = outcomes[u][endpoint]
            if set(obs["labels"]) != topics or any(
                y not in (None, 0, 1) for y in obs["labels"].values()
            ):
                raise ValueError("outcome panel mismatch")
            if not obs["available"] and any(y is not None for y in obs["labels"].values()):
                raise ValueError("unavailable endpoint cannot be labeled")
    return compare(
        roster,
        forecasts,
        outcomes,
        (short, long),
        arm,
        protocol["model"]["seed"],
        protocol["minimum_scored_per_rating_band"],
    )


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ("roster", "forecasts", "outcomes"):
        p.add_argument("--" + name, type=Path, required=True)
    p.add_argument("--short", required=True, help="first inclusive endpoint month (YYYY-MM)")
    p.add_argument("--long", required=True, help="last inclusive endpoint month (YYYY-MM)")
    p.add_argument(
        "--selected", choices=["incumbent", "personal_no_rating", "personal_rating"], required=True
    )
    args = p.parse_args()
    protocol = json.loads(Path(__file__).with_name("protocol.json").read_text())
    result = evaluate(
        json.loads(args.roster.read_bytes()),
        index_rows(args.forecasts),
        index_rows(args.outcomes, "windows"),
        args.short,
        args.long,
        args.selected,
        protocol,
    )
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
