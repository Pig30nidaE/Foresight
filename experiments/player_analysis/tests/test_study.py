import hashlib
import json
from pathlib import Path

import chess
import pytest

from experiments.player_analysis import study
from experiments.player_analysis.contracts import write_records
from experiments.player_analysis.learning_contract import FEATURE_NAMES


def row(actor, partition, index, label=0):
    features = {name: 0.0 for name in FEATURE_NAMES}
    features.update(actor_rating=1000 + 100 * label, opponent_rating=1200, legal_moves=20,
                    time_pressure=float(index % 2), piece_count=32)
    date = "2026-10-02" if partition.endswith("support") or partition == "train" else "2026-11-02"
    return {"row_id": f"{actor}-{partition}-{index}", "revision_id": f"{actor}-{partition}-{index}",
            "source_game_id": f"game-{actor}-{partition}-{index}", "actor": actor, "partition": partition,
            "features": features, "label": label, "selection_probability": 1.0,
            "before_fen": chess.STARTING_FEN, "actual_uci": "e2e4", "ply": 1,
            "started_at": date + "T00:00:00Z", "ended_at": date + "T00:01:00Z",
            "time_class": "rapid", "rating_band": "1000-1600", "history_games": index,
            "increment_seconds": 0, "participant_actors": [actor, "outsider"],
            "participant_roles": {actor: partition.split("_")[0]}}


def config():
    result = json.loads(study.DEFAULT_CONFIG.read_text())
    result["seeds"] = [7]
    result["models"].update(catboost_iterations=5, catboost_depth=2, support_sizes=[2])
    result["evaluation"]["bootstrap_replicates"] = 5
    return result


def test_frozen_config_rejects_mutation_and_test_open(tmp_path):
    path = tmp_path / "config.json"
    value = config()
    path.write_text(json.dumps(value))
    study.initialize(tmp_path / "run", path)
    value["seed"] += 1
    path.write_text(json.dumps(value))
    with pytest.raises(ValueError, match="frozen"):
        study.initialize(tmp_path / "run", path)
    value["evaluation"]["final_test_access"] = "open"
    path.write_text(json.dumps(value))
    with pytest.raises(ValueError, match="never opens"):
        study.initialize(tmp_path / "new", path)


def test_new_user_risk_is_not_a_future_pattern_claim():
    rows = [row("new-user", "development_query", 0)]
    result = study._evaluate_variant({}, rows, config(), 7, lambda model, values: [.2] * len(values))
    assert result["metrics"]["rows"] == 1
    assert result["future_patterns"]["query_rows_without_support"] == 1
    assert result["future_patterns"]["claims"] == []
    assert result["calibration"]["status"] == "failed"


def test_personalization_uses_prefix_not_query_and_preserves_order():
    support = [row("a", "development_support", i, i % 2) for i in range(3)]
    query = [row("b", "development_query", 0), row("a", "development_query", 0)]
    observed = []
    def personalize(model, values, cfg):
        observed.extend(values)
        return {"p": .8, "personalization": {"support_rows": len(values)}}
    probabilities, chosen, _, metadata = study.predict_personalized(
        {"p": .2}, list(reversed(support)), query, 2, {},
        lambda model, values: [model["p"]] * len(values), personalize)
    assert probabilities == [.2, .8]
    assert [r["row_id"] for r in observed] == [r["row_id"] for r in support[:2]]
    assert chosen == observed
    assert metadata["adaptation"]["b"]["status"] == "no_support_population_prediction"
    support[0]["ended_at"] = query[1]["started_at"]
    with pytest.raises(ValueError, match="finish before"):
        study.predict_personalized({}, support, query, 2, {}, lambda m, r: [], personalize)


def test_runner_exports_real_statistical_models_and_calibration(tmp_path):
    rows = [row(actor, "train", i, i % 2) for actor in ("train-a", "train-b") for i in range(8)]
    rows += [row(actor, partition, i, i % 2) for actor, role in (("dev", "development"), ("cal", "calibration"))
             for partition in (role + "_support", role + "_query") for i in range(4)]
    write_records(tmp_path / "learning_rows.jsonl", rows)
    results = study.run_models(tmp_path, config())
    for name in ("B0", "B1", "B2", "B3"):
        result = results[f"{name}-seed-7"]
        assert result["status"] == "ok", result
        assert result["metrics"]["rows"] == 4
        assert result["calibration"]["partition"] == "calibration_query"
        assert result["training"]["training_rows"] == 16
        assert Path(result["artifact"]).is_file()
    for name in ("B2", "B3"):
        personal = results[f"{name}-seed-7-personal-2"]
        assert personal["status"] == "ok", personal
        assert personal["personalization"]["adaptation"]["dev"]["support_rows"] == 2
        from experiments.player_analysis.models.baselines import load_model, predict_model
        checkpoint = personal["personalization"]["adaptation"]["dev"]["artifact"]
        query = [r for r in rows if r["partition"] == "development_query"]
        assert predict_model(load_model(checkpoint), query) == pytest.approx(personal["probabilities"])


def test_report_checksums_cover_final_timing_and_content(tmp_path):
    write_records(tmp_path / "learning_rows.jsonl", [row("train", "train", 0)])
    assert study.main(["report", "--root", str(tmp_path)]) == 0
    checksums = json.loads((tmp_path / "checksums.json").read_text())
    assert "timing_report.json" in checksums
    assert "research_report.json" in checksums
    for relative, digest in checksums.items():
        assert hashlib.sha256((tmp_path / relative).read_bytes()).hexdigest() == digest
