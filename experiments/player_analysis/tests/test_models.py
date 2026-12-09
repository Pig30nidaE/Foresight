import copy
import hashlib
import json

import pytest

from experiments.player_analysis.learning_contract import FEATURE_NAMES
from experiments.player_analysis.models.baselines import (
    fit_models, load_model, personalize_model, predict_model, save_model,
)


def row(index, actor, label, partition="train", pressure=0):
    features = {name: 0.0 for name in FEATURE_NAMES}
    features.update(actor_rating=1000 + index * 7, log_ply=index / 10,
                    time_pressure=pressure, iqp_actor=int(index % 3 == 0))
    return {"row_id": f"{partition}-{actor}-{index}", "revision_id": str(index),
            "source_game_id": str(index), "actor": actor, "partition": partition,
            "features": features, "label": label, "selection_probability": .5 if index % 2 else 1.,
            "before_fen": "fen", "actual_uci": "e2e4", "started_at": f"2026-01-{index % 28 + 1:02}",
            "time_class": "blitz", "rating_band": "middle"}


def train():
    return [row(i, f"user{i % 4}", int(i % 3 == 0), pressure=int(i % 2 == 0)) for i in range(32)]


def fit(name):
    return fit_models(train(), {"candidate": name, "catboost_iterations": 5,
                                "catboost_depth": 2}, 42)[name]


@pytest.mark.parametrize("name", ["B0", "B1", "B2", "B3"])
def test_round_trip_and_labels_not_predictors(name, tmp_path):
    model = fit(name)
    query = [row(i, "new", i % 2, "development_query", i % 2) for i in range(4)]
    if name in ("B2", "B3"):
        support = [row(i + 10, "new", i % 2, "development_support", i % 2) for i in range(4)]
        model = personalize_model(model, support, {})
    before = predict_model(model, query)
    changed = copy.deepcopy(query)
    for r in changed:
        r["label"] = 1 - r["label"]
        r["actual_uci"] = "a2a3"
    assert predict_model(model, changed) == pytest.approx(before)
    path = tmp_path / f"{name}.json"
    save_model(model, path)
    assert predict_model(load_model(path), query) == pytest.approx(before, abs=1e-12)


def test_personalization_shrinks_and_does_not_mutate_population():
    model = fit("B2")
    query = [row(0, "new", 0, "development_query", 1)]
    population = predict_model(model, query)
    empty = personalize_model(model, [], {})
    assert predict_model(empty, query) == pytest.approx(population)
    support = [row(10, "new", 1, "development_support", 1)]
    personalized = personalize_model(model, support, {})
    assert personalized["personalization"]["offsets"][0] > 0
    assert predict_model(personalized, query)[0] > population[0]
    assert predict_model(personalized, query)[0] < 1
    assert predict_model(model, query) == pytest.approx(population)
    assert model["personal_prior"]["training_users"] == 4
    assert "not calibrated" in personalized["personalization"]["interval_status"]


def test_partitions_classes_and_feature_leakage_rejected():
    model = fit("B2")
    for partition in ("development_query", "development_support", "test_support", "test_query"):
        with pytest.raises(ValueError):
            fit_models([row(0, "a", 0), row(1, "b", 1, partition)], {"candidate": "B1"}, 1)
    with pytest.raises(ValueError, match="one class"):
        fit_models([row(0, "a", 0), row(1, "b", 0)], {"candidate": "B1"}, 1)
    for partition in ("train", "development_query", "test_support"):
        with pytest.raises(ValueError):
            personalize_model(model, [row(1, "a", 1, partition)], {})
    with pytest.raises(ValueError, match="sealed"):
        predict_model(model, [row(1, "a", 1, "test_query")])
    leaking = row(1, "a", 1, "development_query")
    leaking["features"]["actual_uci"] = 1
    with pytest.raises(ValueError, match="schema"):
        predict_model(model, [leaking])




def test_selection_weights_are_normalized_and_query_does_not_change_fit():
    rows = train()
    equally_sampled = copy.deepcopy(rows)
    for r in equally_sampled:
        r["selection_probability"] = .25
    full = copy.deepcopy(rows)
    for r in full:
        r["selection_probability"] = 1.
    a = fit_models(equally_sampled, {"candidate": "B1"}, 9)["B1"]
    b = fit_models(full, {"candidate": "B1"}, 9)["B1"]
    assert a["parameters"]["coefficients"] == pytest.approx(b["parameters"]["coefficients"])
    query = [row(0, "new", 1, "development_query")]
    first = predict_model(a, query)
    unrelated = row(1, "new", 0, "development_query")
    unrelated["features"]["actor_rating"] = 999999
    assert predict_model(a, query + [unrelated])[0] == pytest.approx(first[0])
def test_manifest_and_native_corruption_are_rejected(tmp_path):
    model = fit("B3")
    path = tmp_path / "model.json"
    save_model(model, path)
    manifest = json.loads(path.read_text())
    manifest["feature_order"].reverse()
    manifest.pop("sha256")
    encoded = json.dumps(manifest, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode()
    manifest["sha256"] = hashlib.sha256(encoded).hexdigest()
    path.write_text(json.dumps(manifest))
    with pytest.raises(ValueError, match="schema or feature order"):
        load_model(path)
    save_model(model, path)
    native = tmp_path / "model.json.cbm"
    native.write_bytes(native.read_bytes() + b"corrupt")
    with pytest.raises(ValueError, match="checksum"):
        load_model(path)
