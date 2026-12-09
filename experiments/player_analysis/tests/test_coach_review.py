import json

import pytest

from hashlib import sha256
from experiments.player_analysis.coach_review import ingest


ATTESTATION = "I reviewed independently without consulting the key, engine, or another reviewer."


def test_independent_complete_ratings_and_disagreements(tmp_path):
    packets = tmp_path / "packets.json"
    packets.write_text(json.dumps({"packets": [{"id": "a"}, {"id": "b"}]}))
    first = tmp_path / "first.json"
    second = tmp_path / "second.json"
    output = tmp_path / "agreement.json"

    def submission(reviewer, outcomes):
        return {
            "packet_sha256": sha256(packets.read_bytes()).hexdigest(),
            "reviewer_id": reviewer,
            "attestation": ATTESTATION,
            "ratings": [{"packet_id": p, "outcome": v, "explanation": "reviewed"} for p, v in outcomes],
        }

    a = submission("coach one", [("a", "supported"), ("b", "insufficient")])
    b = submission("coach two", [("a", "unsupported"), ("b", "insufficient")])
    first.write_text(json.dumps(a))
    second.write_text(json.dumps(b))
    ingest(packets, first, second, output)
    report = json.loads(output.read_text())
    assert report["overall_agreement"] == 0.5
    assert report["disagreements"] == [{"packet_id": "a", "outcomes": ["supported", "unsupported"]}]
    assert report["missing"] == [[], []]

    for change, message in [
        ({"reviewer_id": " COACH ONE "}, "distinct"),
        ({"ratings": b["ratings"][:1]}, "missing ratings"),
        ({"ratings": b["ratings"] + b["ratings"][:1]}, "duplicate rating"),
        ({"packet_sha256": "other"}, "hash mismatch"),
        ({"attestation": ""}, "attestation"),
        (
            {
                "ratings": [
                    *b["ratings"][:1],
                    {"packet_id": "b", "outcome": "maybe", "explanation": "x"},
                ]
            },
            "invalid rating",
        ),
    ]:
        second.write_text(json.dumps({**b, **change}))
        with pytest.raises(ValueError, match=message):
            ingest(packets, first, second, tmp_path / "invalid.json")
