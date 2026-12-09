"""Development experiments and fail-closed final-test gates, independent of the service."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from dataclasses import asdict
from importlib.metadata import version
import json
import os
from pathlib import Path
import random
import time

from .benchmark import file_hash, provenance
from .cli import identity_salt
from .contracts import DecisionRecord, GameRevision, read_records, stable_hash, write_json, write_records
from .learning_contract import dataset_identity, validate_rows

DEFAULT_CONFIG = Path(__file__).parent / "configs" / "development.json"


def initialize(root: Path, config_path: Path) -> dict:
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    config = json.loads(config_path.read_text())
    path = root / "config.json"
    if path.exists() and json.loads(path.read_text()) != config:
        raise ValueError("A research run cannot silently change its frozen configuration")
    if config["evaluation"]["final_test_access"] != "sealed":
        raise ValueError("This development runner never opens the final test")
    write_json(path, config)
    return config


def run_cohort(root: Path, config: dict, user_agent: str) -> dict:
    from .cohort import build_cohort, prepare_decisions
    salt = identity_salt(root)
    manifest = build_cohort(config, root / "cohort", salt, user_agent)
    prepared = prepare_decisions(manifest, salt, root / "dataset", config)
    write_json(root / "prepared.json", prepared)
    return prepared


def run_labels(root: Path, config: dict, stockfish: str) -> dict:
    from .evaluation import EngineEvaluator
    from .metrics import compare_assessments
    prepared = json.loads((root / "prepared.json").read_text())
    rows = list(read_records(Path(prepared["rows_path"])))
    keys = {(r["revision_id"], r["ply"], r["actor"]) for r in rows}
    decisions = {(d.revision_id, d.ply, d.actor): d
                 for d in read_records(Path(prepared["decisions_path"]), DecisionRecord)
                 if (d.revision_id, d.ply, d.actor) in keys}
    revisions = {key[0] for key in keys}
    games = {g.revision_id: g for g in read_records(Path(prepared["games_path"]), GameRevision)
             if g.revision_id in revisions}
    assessments, engine_metadata, elapsed = {}, {}, {}
    for name in ("reference", "candidate"):
        started = time.perf_counter()
        with EngineEvaluator(stockfish, config["engine"][name], root / "engine_cache") as engine:
            assessments[name] = [engine.assess(games[r["revision_id"]],
                                              decisions[(r["revision_id"], r["ply"], r["actor"])],
                                              r["selection_probability"]) for r in rows]
            engine_metadata[name] = engine.metadata
        elapsed[name] = time.perf_counter() - started
        write_records(root / (name + "_labels.jsonl"), assessments[name])
    rng = random.Random(config["seed"])
    audit_rows = rng.sample(rows, min(config["engine"]["stability_sample"], len(rows)))
    started = time.perf_counter()
    with EngineEvaluator(stockfish, config["engine"]["stability"], root / "engine_cache") as engine:
        audit = [engine.assess(games[r["revision_id"]], decisions[(r["revision_id"], r["ply"], r["actor"])],
                              r["selection_probability"]) for r in audit_rows]
        engine_metadata["stability"] = engine.metadata
    elapsed["stability"] = time.perf_counter() - started
    write_records(root / "stability_labels.jsonl", audit)
    labeled, rejected = [], []
    for row, assessment in zip(rows, assessments["reference"]):
        if assessment.status == "ok" and assessment.mistake is not None:
            labeled.append({**row, "label": int(assessment.mistake),
                            "assessment_policy": assessment.policy_id,
                            "expected_score_loss": assessment.expected_score_loss})
        else:
            rejected.append({"row_id": row["row_id"], "partition": row["partition"],
                             "status": assessment.status, "issues": assessment.issues})
    validate_rows(labeled)
    write_records(root / "learning_rows.jsonl", labeled)
    write_records(root / "rejected_labels.jsonl", rejected)
    audit_keys = {(a.revision_id, a.ply, a.actor) for a in audit}
    reference_audit = [a for a in assessments["reference"] if (a.revision_id, a.ply, a.actor) in audit_keys]
    result = {"requested_labels": len(rows), "usable_labels": len(labeled), "rejected_labels": len(rejected),
              "label_coverage": len(labeled) / len(rows) if rows else None,
              "class_counts": dict(Counter(str(r["label"]) for r in labeled)),
              "partition_counts": dict(Counter(r["partition"] for r in labeled)),
              "engine_comparison": compare_assessments(assessments["reference"], assessments["candidate"]),
              "reference_stability": compare_assessments(audit, reference_audit),
              "dataset_hash": dataset_identity(labeled), "engine_metadata": engine_metadata,
              "seconds": elapsed, "interpretation": "engine-agreement-only; expert labels unavailable"}
    write_json(root / "label_summary.json", result)
    return result


def _chronological(rows: list[dict]) -> list[dict]:
    return sorted(rows, key=lambda r: (r["started_at"], r["source_game_id"], r["ply"], r["row_id"]))


def predict_personalized(model, support, query, limit, config, predict, personalize):
    """Adapt separately by actor from a strict historical prefix; preserve query row order."""
    by_actor = defaultdict(list)
    for row in support:
        by_actor[row["actor"]].append(row)
    query_groups = defaultdict(list)
    for index, row in enumerate(query):
        query_groups[row["actor"]].append((index, row))
    probabilities = [None] * len(query)
    chosen_support, support_predictions, timings, adaptations = [], [], {}, {}
    for actor, indexed in sorted(query_groups.items()):
        selected = _chronological(by_actor[actor])[:limit]
        earliest_query = min(row["started_at"] for _, row in indexed)
        if any((row.get("ended_at") or row["started_at"]) >= earliest_query for row in selected):
            raise ValueError("Support must finish before query begins")
        started = time.perf_counter()
        adapted = personalize(model, selected, config) if selected else model
        timings[actor] = time.perf_counter() - started
        metadata = (adapted.get("adaptation") or adapted.get("personalization")) if isinstance(adapted, dict) else getattr(adapted, "metadata", {})
        adaptations[actor] = metadata if selected else {"status": "no_support_population_prediction"}
        predicted = predict(adapted, [row for _, row in indexed])
        for (index, _), probability in zip(indexed, predicted, strict=True):
            probabilities[index] = probability
        chosen_support.extend(selected)
        support_predictions.extend(predict(adapted, selected) if selected else [])
    return probabilities, chosen_support, support_predictions, {"seconds_by_actor": timings, "adaptation": adaptations}


def _evaluate_variant(model, rows, config, seed, predict, personalize=None, support_limit=12) -> dict:
    from .study_evaluation import (apply_calibration, calibrate_intercept, evaluate_future_patterns,
                                   evaluate_predictions)
    development = [r for r in rows if r["partition"] == "development_query"]
    calibration = [r for r in rows if r["partition"] == "calibration_query"]
    support = [r for r in rows if r["partition"] == "development_support"]
    cal_support = [r for r in rows if r["partition"] == "calibration_support"]
    started = time.perf_counter()
    personalization = None
    if personalize:
        dev_probs, selected_support, support_probs, personalization = predict_personalized(
            model, support, development, support_limit, config["models"], predict, personalize)
        cal_probs, _, _, cal_personalization = predict_personalized(
            model, cal_support, calibration, support_limit, config["models"], predict, personalize)
        personalization["calibration"] = cal_personalization
    else:
        dev_probs, cal_probs = predict(model, development), predict(model, calibration)
        selected_support = support
        support_probs = predict(model, support)
    prediction_seconds = time.perf_counter() - started
    evaluation_kwargs = {"seed": seed, "bootstrap_replicates": config["evaluation"]["bootstrap_replicates"]}
    metrics = evaluate_predictions(development, dev_probs, **evaluation_kwargs)
    calibration_result, calibrated_metrics = None, None
    try:
        calibration_result = calibrate_intercept(calibration, cal_probs)
        calibrated_probs = apply_calibration(dev_probs, calibration_result)
        calibrated_metrics = evaluate_predictions(development, calibrated_probs, **evaluation_kwargs)
    except ValueError as error:
        calibration_result = {"status": "failed", "reason": str(error)}
    seen_positions = {" ".join(r["before_fen"].split()[:4]) for r in rows if r["partition"] == "train"}
    strict = [(r, p) for r, p in zip(development, dev_probs)
              if " ".join(r["before_fen"].split()[:4]) not in seen_positions]
    strict_metrics = evaluate_predictions([r for r, _ in strict], [p for _, p in strict], **evaluation_kwargs)
    supported_actors = {r["actor"] for r in selected_support}
    future_pairs = [(r, p) for r, p in zip(development, dev_probs) if r["actor"] in supported_actors]
    future = evaluate_future_patterns(selected_support, [r for r, _ in future_pairs],
                                      support_probs, [p for _, p in future_pairs])
    future["query_rows_without_support"] = len(development) - len(future_pairs)
    future["new_user_policy"] = "risk scored; no personal pattern claim without support"
    return {"metrics": metrics, "calibration": calibration_result, "calibrated_metrics": calibrated_metrics,
            "strict_unseen_position_metrics": strict_metrics, "strict_retained": len(strict),
            "query_rows": len(development), "query_row_ids": [r["row_id"] for r in development],
            "probabilities": dev_probs, "personalization": personalization, "support_limit": support_limit,
            "future_patterns": future, "prediction_and_personalization_seconds": prediction_seconds}


def run_models(root: Path, config: dict) -> dict:
    from .models.baselines import fit_models, load_model, personalize_model, predict_model, save_model
    from .study_evaluation import paired_compare
    rows = list(read_records(root / "learning_rows.jsonl"))
    train = [r for r in rows if r["partition"] == "train"]
    query = [r for r in rows if r["partition"] == "development_query"]
    results = {}
    for seed in config["seeds"]:
        for candidate in ("B0", "B1", "B2", "B3"):
            key = f"{candidate}-seed-{seed}"
            started = time.perf_counter()
            try:
                model = fit_models(train, {**config["models"], "candidate": candidate}, seed)[candidate]
                fitting_seconds = time.perf_counter() - started
                artifact = root / "models" / (key + ".json")
                artifact.parent.mkdir(parents=True, exist_ok=True)
                save_model(model, artifact)
                restored = load_model(artifact)
                probe = query[:2] or train[:2]
                if any(abs(a - b) > 1e-10 for a, b in zip(predict_model(model, probe), predict_model(restored, probe))):
                    raise ValueError("Saved model predictions differ from fitted model")
                evaluated = _evaluate_variant(model, rows, config, seed, predict_model)
                results[key] = {"status": "ok", "candidate": candidate, "seed": seed,
                                "fitting_seconds": fitting_seconds, "artifact": str(artifact),
                                "training": {**model["metadata"], "parameters": model["parameters"],
                                             "personal_prior": model.get("personal_prior")}, **evaluated}
                if candidate in ("B2", "B3"):
                    for count in config["models"]["support_sizes"]:
                        personal_key = key + f"-personal-{count}"
                        try:
                            def persist_personal(model, support, settings):
                                adapted = personalize_model(model, support, settings)
                                path = root / "models" / (personal_key + "-" + stable_hash(support[0]["actor"])[:12] + ".json")
                                adapted["personalization"]["artifact"] = str(path)
                                save_model(adapted, path)
                                return adapted
                            evaluated = _evaluate_variant(model, rows, config, seed, predict_model,
                                                          persist_personal, count)
                            results[personal_key] = {"status": "ok", "candidate": candidate + "-personalized",
                                                     "seed": seed, "artifact": str(artifact), **evaluated}
                        except Exception as error:
                            results[personal_key] = {"status": "failed", "candidate": candidate + "-personalized",
                                                     "seed": seed, "error": f"{type(error).__name__}: {error}"}
            except Exception as error:
                results[key] = {"status": "failed", "candidate": candidate, "seed": seed,
                                "error": f"{type(error).__name__}: {error}", "seconds": time.perf_counter() - started}
            write_json(root / "model_results.json", results)
        baseline = results.get(f"B1-seed-{seed}", {})
        if baseline.get("status") == "ok":
            for result in results.values():
                if result.get("seed") == seed and result.get("status") == "ok":
                    result["paired_vs_B1"] = paired_compare(query, baseline["probabilities"], result["probabilities"],
                                                           seed=seed, replicates=config["evaluation"]["bootstrap_replicates"])
    write_json(root / "model_results.json", results)
    return results


def _macro_brier(result: dict) -> float | None:
    metrics = result.get("metrics", {})
    macro = metrics.get("macro", metrics.get("user_macro", {}))
    return macro.get("brier")


def run_neural(root: Path, config: dict, assets_path: Path) -> dict:
    from .models.pretrained import prepare_assets, fit_neural, predict_neural, save_neural, load_neural
    from .models.adaptation import adapt_neural
    rows = list(read_records(root / "learning_rows.jsonl"))
    train = [r for r in rows if r["partition"] == "train"]
    results = {}
    try:
        assets = prepare_assets(assets_path)
        write_json(root / "neural_assets.json", assets)
    except Exception as error:
        result = {"assets": {"status": "failed", "error": f"{type(error).__name__}: {error}"}}
        write_json(root / "neural_results.json", result)
        return result
    neural_config = {**config["models"], **config["neural"]}
    for seed in config["seeds"]:
        key = f"B4-seed-{seed}"
        started = time.perf_counter()
        try:
            model = fit_neural("B4", train, assets, neural_config, seed)
            fit_seconds = time.perf_counter() - started
            artifact = root / "models" / key
            save_neural(model, artifact)
            restored = load_neural(artifact)
            probe = [r for r in rows if r["partition"] == "development_query"][:2] or train[:2]
            if any(abs(a - b) > 1e-7 for a, b in zip(predict_neural(model, probe), predict_neural(restored, probe))):
                raise ValueError("Saved neural model predictions differ from fitted model")
            del restored
            evaluated = _evaluate_variant(model, rows, config, seed, predict_neural)
            results[key] = {"status": "ok", "candidate": "B4", "seed": seed,
                            "fitting_seconds": fit_seconds, "artifact": str(artifact),
                            "training": model.get("training"), **evaluated}
        except Exception as error:
            results[key] = {"status": "failed", "candidate": "B4", "seed": seed,
                            "error": f"{type(error).__name__}: {error}", "seconds": time.perf_counter() - started}
        write_json(root / "neural_results.json", results)
    statistical = json.loads((root / "model_results.json").read_text())
    b1 = [_macro_brier(statistical.get(f"B1-seed-{seed}", {})) for seed in config["seeds"]]
    b4 = [_macro_brier(results.get(f"B4-seed-{seed}", {})) for seed in config["seeds"]]
    complete = all(value is not None for value in b1 + b4)
    improvement = sum(b1) / len(b1) - sum(b4) / len(b4) if complete else None
    required = config["neural"]["p4_minimum_brier_improvement"]
    proceed = improvement is not None and improvement >= required
    results["P4_decision"] = {"status": "run_feasibility" if proceed else "not_indicated",
                              "rule": "mean B4 vs B1 development macro Brier improvement across all declared seeds",
                              "improvement": improvement, "required": required,
                              "reason": "conditional-risk Brier improved; diagnostic validity unestablished" if proceed else
                                        "additional representation benefit not established; do not escalate complexity",
                              "production_selection": False}
    if proceed:
        seed = config["seeds"][0]
        for candidate in ("B5", "B6"):
            started = time.perf_counter()
            try:
                model = fit_neural(candidate, train, assets, neural_config, seed)
                fit_seconds = time.perf_counter() - started
                artifact = root / "models" / f"{candidate}-seed-{seed}"
                save_neural(model, artifact)
                evaluated = _evaluate_variant(model, rows, config, seed, predict_neural)
                results[candidate] = {"status": "ok", "candidate": candidate, "seed": seed,
                                      "fitting_seconds": fit_seconds, "training": model.get("training"),
                                      "artifact": str(artifact), **evaluated}
                if candidate == "B5":
                    def adapt(model, support, _):
                        adapted = adapt_neural(model, support, neural_config)
                        path = root / "models" / ("B5-personal-" + stable_hash(support[0]["actor"])[:12] + ".pt")
                        adapted["adaptation"]["artifact"] = str(path)
                        save_neural(adapted, path)
                        return adapted
                    evaluated = _evaluate_variant(model, rows, config, seed, predict_neural, adapt,
                                                  max(config["models"]["support_sizes"]))
                    results["B5-personalized"] = {"status": "ok", "candidate": "B5-personalized",
                                                  "seed": seed, **evaluated}
            except Exception as error:
                results[candidate] = {"status": "failed", "candidate": candidate,
                                      "error": f"{type(error).__name__}: {error}",
                                      "seconds": time.perf_counter() - started}
            write_json(root / "neural_results.json", results)
    write_json(root / "neural_results.json", results)
    return results


def run_tactical(root: Path, config: dict, stockfish: str) -> dict:
    from .evaluation import EngineEvaluator
    from .tactical import audit_tactical_decision
    challenge_path = Path(__file__).parent / "configs" / "tactical_challenge.json"
    challenge = json.loads(challenge_path.read_text())
    cases = challenge["cases"]
    import chess
    observations, failures = [], []
    with EngineEvaluator(stockfish, config["engine"]["reference"], root / "engine_cache") as engine:
        for case in cases:
            try:
                moves = tuple(case["moves"])
                ply = case["focus_ply"]
                board = chess.Board(case["initial_fen"])
                for move in moves[:ply - 1]:
                    board.push_uci(move)
                revision = stable_hash(case)
                game = GameRevision("synthetic", case["id"], revision, stable_hash(moves), case["initial_fen"],
                                    None, None, "challenge-white", "challenge-black", None, None,
                                    "60", 60, 0, "unknown", "*", None, "standard", "synthetic-challenge",
                                    moves, "ok")
                decision = DecisionRecord(revision, ply, game.white if board.turn else game.black,
                                          "white" if board.turn else "black", board.fen(en_passant="fen"),
                                          moves[ply - 1], None, None, None, "unknown", "synthetic")
                found = audit_tactical_decision(game, decision, engine, challenge["config"])
                observations.append({"case_id": case["id"], "case": case["case"],
                                     "observations": [asdict(o) for o in found]})
            except Exception as error:
                failures.append({"case_id": case["id"], "error": f"{type(error).__name__}: {error}"})
        metadata = engine.metadata
    result = {"source": "synthetic-semantic-challenge-not-expert-validated-not-population",
              "cases": observations, "failures": failures, "engine": metadata,
              "challenge_sha256": file_hash(challenge_path), "independent_accuracy": None}
    write_json(root / "tactical_results.json", result)
    return result


def run_report(root: Path, config: dict) -> dict:
    from .audit import audit_dataset, build_gate_report, validate_expert_annotations
    from .situations import SITUATION_CAPABILITIES
    rows = list(read_records(root / "learning_rows.jsonl"))
    audit = audit_dataset(rows)
    rubric = json.loads((Path(__file__).parent / "configs" / "expert_rubric.json").read_text())
    experts = validate_expert_annotations(None, [], rubric)
    def artifact(name):
        path = root / name
        return json.loads(path.read_text()) if path.exists() else {"status": "not_run", "reason": "artifact absent"}
    model_results, neural_results = artifact("model_results.json"), artifact("neural_results.json")
    evidence = {**model_results, **{k: v for k, v in neural_results.items() if isinstance(v, dict) and v.get("candidate")},
                "pilot": artifact("label_summary.json"), "P2": model_results,
                "P3": {"B3": {k: v for k, v in model_results.items() if k.startswith("B3")},
                       "neural": neural_results, "tactical": artifact("tactical_results.json")},
                "P4": neural_results.get("P4_decision", {"status": "not_run"}),
                "artifact_export": {"status": "research_only", "adopted_model": None},
                "preregistered_candidate_and_criteria": False}
    gates = build_gate_report(config, audit, evidence, experts, SITUATION_CAPABILITIES)
    metadata = provenance(Path(__file__).resolve().parents[2])
    metadata["learning_dependencies"] = {name: version(name) for name in
                                          ("numpy", "scipy", "scikit-learn", "catboost", "torch", "einops")}
    write_json(root / "dataset_audit.json", audit)
    write_json(root / "expert_audit.json", experts)
    write_json(root / "gates.json", gates)
    write_json(root / "provenance.json", metadata)
    report = {"experiment_id": config["experiment_id"], "config_hash": stable_hash(config),
              "dataset": artifact("prepared.json"), "labels": artifact("label_summary.json"),
              "models": model_results, "neural": neural_results, "tactical": artifact("tactical_results.json"),
              "gates": gates, "expert_audit": experts, "adopted_model": None,
              "E2_E3": {"status": "deferred", "reason": "No validated reference/tactical quality gate; approximation cannot be selected on speed alone"},
              "final_test_access": "sealed", "production_integration": "blocked"}
    write_json(root / "research_report.json", report)
    return report


def publish_checksums(root: Path) -> None:
    # Relative checksums make private research artifacts independently inspectable.
    paths = sorted(p for p in root.rglob("*") if p.is_file() and p.name != "checksums.json"
                   and "engine_cache" not in p.parts and p.name != ".identity_salt")
    write_json(root / "checksums.json", {str(path.relative_to(root)): file_hash(path) for path in paths})



def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stage", choices=("cohort", "label", "models", "neural", "tactical", "report", "all"))
    parser.add_argument("--root", type=Path, default=Path(".artifacts/player_analysis/development-v1"))
    parser.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    parser.add_argument("--stockfish", default="/opt/homebrew/bin/stockfish")
    parser.add_argument("--assets", type=Path, default=Path(".artifacts/player_analysis/neural_assets"))
    parser.add_argument("--user-agent", default="Foresight-offline-research/0.2")
    args = parser.parse_args(argv)
    old_umask = os.umask(0o077)
    try:
        root = args.root.resolve()
        config = initialize(root, args.config)
        stages = ("cohort", "label", "models", "neural", "tactical", "report") if args.stage == "all" else (args.stage,)
        timings = {}
        for stage in stages:
            print(f"Starting {stage}", flush=True)
            started = time.perf_counter()
            try:
                if stage == "cohort":
                    result = run_cohort(root, config, args.user_agent)
                elif stage == "label":
                    result = run_labels(root, config, args.stockfish)
                elif stage == "models":
                    result = run_models(root, config)
                elif stage == "neural":
                    result = run_neural(root, config, args.assets)
                elif stage == "tactical":
                    result = run_tactical(root, config, args.stockfish)
                else:
                    result = run_report(root, config)
                timings[stage] = {"status": "completed", "seconds": time.perf_counter() - started}
            except Exception as error:
                timings[stage] = {"status": "failed", "seconds": time.perf_counter() - started,
                                  "error": f"{type(error).__name__}: {error}"}
                write_json(root / (stage + "_failure.json"), timings[stage])
                write_json(root / ("timing_" + args.stage + ".json"), timings)
                raise
            write_json(root / ("timing_" + args.stage + ".json"), timings)
            if stage == "report":
                publish_checksums(root)
            print(f"Completed {stage}: {timings[stage]['seconds']:.3f}s", flush=True)
        print(json.dumps({"root": str(root), "stages": list(stages), "final_test": "sealed"}))
        return 0
    finally:
        os.umask(old_umask)


if __name__ == "__main__":
    raise SystemExit(main())
