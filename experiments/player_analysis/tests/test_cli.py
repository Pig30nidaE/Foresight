from __future__ import annotations

import argparse
import json
import os

import pytest

from experiments.player_analysis import cli
from experiments.player_analysis.contracts import DecisionRecord, stable_hash


def decision(revision, ply, actor="target"):
    return DecisionRecord(revision, ply, actor, "white", "unused", "e2e4", 60, 59, 1, "known", "test")


def test_sampling_retains_population_probability_and_order_independence():
    rows = [decision("r", n) for n in range(1, 101)]
    rows += [decision("r", 101, "opponent"), decision("invalid", 1)]
    first, probability = cli.sample_decisions(rows, {"r"}, "target", 12, 19)
    second, _ = cli.sample_decisions(list(reversed(rows)), {"r"}, "target", 12, 19)
    assert first == second
    assert probability == 12 / 100
    assert len({(d.revision_id, d.ply) for d in first}) == 12
    assert all(d.actor == "target" and d.revision_id == "r" for d in first)
    all_rows, probability = cli.sample_decisions(rows, {"r"}, "target", 200, 19)
    assert len(all_rows) == 100 and probability == 1
    assert cli.sample_decisions([], set(), "target", 12, 19) == ([], None)


@pytest.mark.parametrize("mutation", [
    lambda c: c.update(schema_version="unknown"),
    lambda c: c["scope"].update(months=["2022/09", "2022/10"]),
    lambda c: c["scope"].update(cohort_role="train"),
    lambda c: c["scope"].update(max_label_decisions=0),
    lambda c: c["split"].update(test_access="open"),
    lambda c: c["evaluation"]["candidate"].update(nodes=0),
    lambda c: c["evaluation"]["candidate"].update(policy_id=c["evaluation"]["reference"]["policy_id"]),
])
def test_incompatible_or_leaking_config_fails(tmp_path, mutation):
    config = json.loads(cli.DEFAULT_CONFIG.read_text())
    mutation(config)
    path = tmp_path / "config.json"
    path.write_text(json.dumps(config))
    with pytest.raises(ValueError):
        cli.load_config(path)


def test_identity_is_reused_and_empty_identity_fails(tmp_path):
    salt = cli.identity_salt(tmp_path)
    assert cli.identity_salt(tmp_path) == salt
    assert (tmp_path / ".identity_salt").stat().st_mode & 0o777 == 0o600
    (tmp_path / ".identity_salt").write_text("")
    with pytest.raises(ValueError, match="empty"):
        cli.identity_salt(tmp_path)


def raw_game(pgn=None):
    return {"url": "https://www.chess.com/game/live/12345678", "rules": "chess", "time_control": "60+1",
            "end_time": 1661990520, "white": {"username": "any_hogs", "rating": 1200, "result": "win"},
            "black": {"username": "opponent", "rating": 1200, "result": "resigned"},
            "pgn": pgn or '[Event "test"]\n[Site "Chess.com"]\n[Date "2022.09.01"]\n'
            '[UTCDate "2022.09.01"]\n[UTCTime "00:00:00"]\n[White "any_hogs"]\n'
            '[Black "opponent"]\n[Result "1-0"]\n[TimeControl "60+1"]\n\n'
            '1. e4 {[%clk 0:01:00]} e5 {[%clk 0:01:00]} 2. Nf3 {[%clk 0:00:59]} '
            'Nc6 {[%clk 0:00:59]} 1-0'}


def test_revisions_are_not_silently_replaced(tmp_path):
    raw = raw_game()
    changed = raw_game(raw["pgn"].replace("0:00:59", "0:00:58"))
    path = tmp_path / "archive.json"
    path.write_text(json.dumps({"games": [raw, raw, changed]}))
    games, active, decisions, summary = cli.normalize_inputs([path], "private-test-salt")
    assert len(games) == 2
    assert active == [] and decisions == []
    assert summary["conflicting_canonical_games"] == 1


def test_opposite_player_archives_deduplicate_identical_revision(tmp_path):
    first, second = tmp_path / "white.json", tmp_path / "black.json"
    for path in (first, second):
        path.write_text(json.dumps({"games": [raw_game()]}))
    games, active, decisions, summary = cli.normalize_inputs([first, second], "private-test-salt")
    assert len(games) == len(active) == 1
    assert len(decisions) == 4
    assert summary["conflicting_canonical_games"] == 0


@pytest.mark.skipif(not os.environ.get("STOCKFISH"), reason="STOCKFISH required for actual CLI engine integration")
def test_local_archive_to_real_engine_and_report(tmp_path):
    archive = tmp_path / "archive.json"
    archive.write_text(json.dumps({"games": [raw_game()]}))
    config = json.loads(cli.DEFAULT_CONFIG.read_text())
    config["evaluation"]["reference"]["nodes"] = 1000
    config["evaluation"]["candidate"]["nodes"] = 500
    config["scope"]["max_label_decisions"] = 2
    config_path = tmp_path / "config.json"
    config_path.write_text(json.dumps(config))
    args = argparse.Namespace(config=config_path, artifacts=tmp_path / "private", raw_archive=archive,
                              stockfish=os.environ["STOCKFISH"], user_agent="test")
    run, status = cli.run_pilot(args)
    manifest = json.loads((run / "run.json").read_text())
    assert status in {0, 2}  # A low-node unstable label must be retained, never promoted to success.
    assert manifest["status"] in {"completed_pilot", "labels_incomplete"}
    assert manifest["adoption_status"] == "blocked"
    assert manifest["input_sha256"][str(archive)] == cli.file_hash(archive)
    assert manifest["config_hash"] == stable_hash(config)
    sampling = json.loads((run / "sampling.json").read_text())
    assert sampling["sample_count"] == 2 and sampling["selection_probability"] == 1
    labels = [json.loads(row) for row in (run / "reference_assessments.jsonl").read_text().splitlines()]
    assert len(labels) == 2 and {row["ply"] for row in labels} == {1, 3}
    assert all(row["best"] is not None and row["actual"] is not None for row in labels)
    report = json.loads((run / "report.json").read_text())
    assert "any_hogs" not in json.dumps(report)
    assert manifest["timing"]["elapsed_seconds"] > 0
    assert manifest["artifact_sha256"]["report.json"] == cli.file_hash(run / "report.json")
    assert json.loads((run / "split.json").read_text())["games"][0]["partition"] == "case_study"
