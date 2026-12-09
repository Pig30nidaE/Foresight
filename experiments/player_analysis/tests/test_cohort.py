import json
from pathlib import Path

import pytest

from experiments.player_analysis import cohort
from experiments.player_analysis.contracts import pseudonym


def config():
    return {"seed": 7, "cohort": {"countries": ["KR", "US"], "source": "https://api.chess.com/pub/country/{country}/players", "users_per_country": 2, "roles_per_country": ["train", "test"], "months": ["2026/10", "2026/11"], "reserved_users": ["any_hogs"], "population_claim": "convenience", "support_before": "2026-11-01T00:00:00Z", "query_after": "2026-11-01T00:00:00Z"}, "sampling": {"max_decisions_per_actor_partition": 1, "required_time_classes": ["bullet", "blitz", "rapid"], "rating_bands": [0, 1000, 1600, 10000]}}


def test_frozen_before_fetch_dedup_and_sealed(monkeypatch, tmp_path):
    class Response:
        status = 200
        def __enter__(self): return self
        def __exit__(self, *args): pass
        def read(self): return json.dumps({"players": ["A", "B", "C", "any_hogs"]}).encode()
    monkeypatch.setattr(cohort, "urlopen", lambda *args, **kwargs: Response())
    calls = []
    def collect(username, months, directory, agent):
        frozen = json.loads((tmp_path / "cohort.json").read_text())
        assert len(frozen["users"]) == 3
        calls.append(username)
        return {"archives": [{"status": "failed", "month": months[0]}]}
    monkeypatch.setattr(cohort, "collect_archives", collect)
    manifest = cohort.build_cohort(config(), tmp_path, "salt", "test-agent")
    assert len({u["username"] for u in manifest["users"]}) == 3
    assert "any_hogs" not in {u["username"] for u in manifest["users"]}
    assert set(calls) == {u["username"] for u in manifest["users"] if u["role"] != "test"}
    assert manifest["gaps"][0]["missing"] == 1
    assert all(f["sha256"] for f in manifest["frames"])
    frozen_users = [(u["username"], u["actor"], u["role"], u["country"]) for u in manifest["users"]]
    def no_frame(*args, **kwargs):
        raise AssertionError("resuming must not fetch country frames")
    monkeypatch.setattr(cohort, "urlopen", no_frame)
    resumed = cohort.build_cohort(config(), tmp_path, "salt", "test-agent")
    assert [(u["username"], u["actor"], u["role"], u["country"]) for u in resumed["users"]] == frozen_users
    assert all(u["acquisition_history"][0][0]["status"] == "failed" for u in resumed["users"] if u["role"] != "test")
    with pytest.raises(ValueError, match="mismatch"):
        cohort.build_cohort(config(), tmp_path, "different-salt", "test-agent")
    changed = config()
    changed["seed"] += 1
    with pytest.raises(ValueError, match="mismatch"):
        cohort.build_cohort(changed, tmp_path, "salt", "test-agent")


def test_role_count_must_match_sample_size(tmp_path):
    cfg = config()
    cfg["cohort"]["roles_per_country"] = ["train"]
    with pytest.raises(ValueError, match="roles_per_country"):
        cohort.build_cohort(cfg, tmp_path, "salt", "test-agent")


def game(number, white, black, start, end, moves="1. e4 e5 1-0"):
    return {"url": f"https://www.chess.com/game/live/{number}", "rules": "chess", "white": {"username": white, "rating": 1200}, "black": {"username": black, "rating": 1200}, "time_control": "60+2", "start_time": start, "end_time": end, "pgn": '[Result "1-0"]\n\n' + moves}


def test_no_heldout_or_reserved_leakage_and_uniform_probability(tmp_path):
    cfg = config()
    names = {"a": "train", "b": "calibration", "c": "development", "d": "test"}
    games = [game(1, "a", "outsider", "2026-10-01T00:00:00Z", "2026-10-01T00:01:00Z"),
             game(2, "a", "any_hogs", "2026-10-01T00:00:00Z", "2026-10-01T00:01:00Z"),
             game(3, "a", "d", "2026-10-01T00:00:00Z", "2026-10-01T00:01:00Z"),
             game(4, "b", "c", "2026-10-01T00:00:00Z", "2026-10-01T00:01:00Z"),
             game(5, "b", "outsider", "2026-11-01T00:00:00Z", "2026-11-01T00:01:00Z"),
             game(6, "b", "outsider", "2026-11-02T00:00:00Z", "2026-11-02T00:01:00Z")]
    path = tmp_path / "archive.json"
    path.write_text(json.dumps({"games": games + [games[0]]}))
    users = [{"username": n, "actor": pseudonym(n, "salt"), "role": role, "country": "KR", "archives": [{"status": "ok", "path": str(path), "month": "2026/10"}] if n == "a" else []} for n, role in names.items()]
    result = cohort.prepare_decisions({"users": users}, "salt", tmp_path / "out", cfg)
    rows = [json.loads(line) for line in Path(result["rows_path"]).read_text().splitlines()]
    assert {r["partition"] for r in rows} == {"train", "calibration_query"}
    assert {r["source_game_id"] for r in rows} == {"live/1", "live/6"}
    assert all(r["label"] is None for r in rows)
    split = json.loads(Path(result["split_path"]).read_text())
    reasons = {x["reason"] for x in split["games"]}
    assert {"reserved_participant", "sealed_test_participant", "mixed_calibration_development", "ambiguous_or_equal_cutoff"} <= reasons
    assert result["summary"]["counts"]["canonical_games"] == 6
