"""Validate two independent, blinded submissions. Treat the local agreement report as private."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path


def ingest(packet_path, first, second, out):
    raw = packet_path.read_bytes()
    packet = json.loads(raw)
    packet_hash = sha256(raw).hexdigest()
    expected = {p["id"] for p in packet["packets"]}
    if len(expected) != len(packet["packets"]) or not expected:
        raise ValueError("empty or duplicate packet set")
    submissions = [json.loads(p.read_bytes()) for p in (first, second)]
    reviews = []
    for submission in submissions:
        reviewer = submission.get("reviewer_id")
        if not isinstance(reviewer, str) or not reviewer.strip() or reviewer.startswith("REPLACE"):
            raise ValueError("reviewer ID required")
        if submission.get("packet_sha256") != packet_hash:
            raise ValueError("rating packet hash mismatch")
        if (
            submission.get("attestation")
            != "I reviewed independently without consulting the key, engine, or another reviewer."
        ):
            raise ValueError("independence attestation required")
        mapped = {}
        for rating in submission.get("ratings", []):
            pid = rating.get("packet_id")
            if pid in mapped:
                raise ValueError("duplicate rating: " + str(pid))
            if pid not in expected:
                raise ValueError("unknown packet: " + str(pid))
            if (
                rating.get("outcome") not in ("supported", "unsupported", "insufficient")
                or not isinstance(rating.get("explanation"), str)
                or not rating["explanation"].strip()
                or rating["explanation"] == "REPLACE"
            ):
                raise ValueError("invalid rating: " + str(pid))
            mapped[pid] = rating["outcome"]
        missing = sorted(expected - mapped.keys())
        if missing:
            raise ValueError("missing ratings: " + ", ".join(missing))
        reviews.append(mapped)
    if (
        submissions[0]["reviewer_id"].strip().casefold()
        == submissions[1]["reviewer_id"].strip().casefold()
    ):
        raise ValueError("reviewer IDs must be distinct")
    agreement = sum(reviews[0][pid] == reviews[1][pid] for pid in expected)
    report = {
        "packet_sha256": packet_hash,
        "reviewer_ids": [s["reviewer_id"] for s in submissions],
        "packets": len(expected),
        "missing": [[], []],
        "outcomes": [dict(Counter(r.values())) for r in reviews],
        "agreements": agreement,
        "overall_agreement": agreement / len(expected),
        "disagreements": [
            {"packet_id": pid, "outcomes": [r[pid] for r in reviews]}
            for pid in sorted(expected)
            if reviews[0][pid] != reviews[1][pid]
        ],
    }
    with out.open("x", encoding="utf-8") as file:
        json.dump(report, file, indent=2, allow_nan=False)
        file.write("\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("packets", "first", "second", "out"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    ingest(args.packets, args.first, args.second, args.out)
