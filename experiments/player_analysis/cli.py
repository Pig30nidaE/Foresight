"""Run with: python -m experiments.player_analysis.cli pilot --stockfish /path/to/stockfish."""
from __future__ import annotations

import argparse
from collections import Counter
from dataclasses import asdict, replace
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import random
import secrets
import sys
import uuid

from .benchmark import Timings, file_hash, provenance
from .contracts import SCHEMA_VERSION, pseudonym, stable_hash, write_json, write_records
from .data import build_split_manifest, collect_archives, normalize_archive
from .evaluation import EngineEvaluator
from .metrics import compare_assessments
from .reporting import build_report
from .situations import SITUATION_CAPABILITIES, detect_situations

DEFAULT_CONFIG = Path(__file__).parent / "configs" / "pilot.json"


def load_config(path: Path) -> dict:
    config = json.loads(path.read_text())
    if config["schema_version"] != SCHEMA_VERSION or config["phase"] != "P1":
        raise ValueError("This command supports only the versioned P1 pilot contract")
    scope = config["scope"]
    if len(scope["months"]) != 1 or scope["cohort_role"] != "case_study_only":
        raise ValueError("P1 pilot requires one explicitly declared month and case-study-only use")
    if scope["max_label_decisions"] < 1:
        raise ValueError("max_label_decisions must be positive")
    if config["split"]["test_access"] != "closed":
        raise ValueError("Final test access must remain closed during P1")
    for name in ("reference", "candidate"):
        policy = config["evaluation"][name]
        if policy["nodes"] < 1 or policy["threads"] != 1 or policy["hash_mb"] < 1:
            raise ValueError("Pilot requires positive nodes/hash and single-thread searches")
        if not 0 < policy["mistake_threshold"] < 1:
            raise ValueError("Expected-score mistake threshold must be in (0,1)")
    if config["evaluation"]["reference"]["policy_id"] == config["evaluation"]["candidate"]["policy_id"]:
        raise ValueError("Reference and candidate policies must have distinct IDs")
    return config


def identity_salt(root: Path) -> str:
    path = root / ".identity_salt"
    try:
        with path.open("x") as stream:
            salt = secrets.token_hex(32)
            stream.write(salt)
        path.chmod(0o600)
    except FileExistsError:
        salt = path.read_text().strip()
    if not salt:
        raise ValueError("Identity salt is empty; refusing to change existing pseudonyms")
    return salt


def normalize_inputs(paths: list[Path], salt: str) -> tuple[list, list, list, dict]:
    # The P1 CLI deliberately accepts one month, not an unbounded in-memory corpus.
    games_by_revision, decisions_by_revision = {}, {}
    for path in paths:
        for game, decisions in normalize_archive(path, salt):
            previous = games_by_revision.get(game.revision_id)
            if previous is not None:
                if replace(previous, source=game.source) != game:
                    raise ValueError("Conflicting metadata for the same PGN revision")
                continue
            games_by_revision[game.revision_id] = game
            decisions_by_revision[game.revision_id] = decisions
    games = list(games_by_revision.values())
    revisions = Counter((g.platform, g.source_game_id) for g in games)
    conflicting = {key for key, count in revisions.items() if count > 1}
    active = [g for g in games if (g.platform, g.source_game_id) not in conflicting]
    active_ids = {g.revision_id for g in active}
    decisions = [d for rid, rows in decisions_by_revision.items() if rid in active_ids for d in rows]
    summary = {"unique_revisions": len(games), "active_games": len(active),
               "conflicting_canonical_games": len(conflicting),
               "conflicting_revision_policy": "exclude-all-revisions-until-source-adjudication",
               "statuses": dict(Counter(g.status for g in games)),
               "issues": dict(Counter(issue for g in games for issue in g.issues)),
               "active_decisions": len(decisions)}
    return games, active, decisions, summary


def sample_decisions(decisions: list, eligible_revisions: set[str], actor: str,
                     limit: int, seed: int) -> tuple[list, float | None]:
    population = sorted((d for d in decisions if d.actor == actor and d.revision_id in eligible_revisions),
                        key=lambda d: (d.revision_id, d.ply))
    if not population:
        return [], None
    count = min(limit, len(population))
    sample = random.Random(seed).sample(population, count)
    return sorted(sample, key=lambda d: (d.revision_id, d.ply)), count / len(population)


def run_pilot(args: argparse.Namespace) -> tuple[Path, int]:
    timers = Timings()
    config = load_config(args.config)
    root = args.artifacts.resolve()
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:8]
    run = root / "runs" / run_id
    run.mkdir(parents=True, mode=0o700)
    write_json(run / "config.json", config)
    try:
        with timers.stage("provenance_and_identity"):
            salt = identity_salt(root)
            actor = pseudonym(config["scope"]["username"], salt)
            metadata = provenance(Path(__file__).resolve().parents[2])
            write_json(run / "provenance.json", metadata)
        with timers.stage("acquisition"):
            if args.raw_archive:
                raw = args.raw_archive.resolve()
                acquisition = {"mode": "local-raw-PGN-archive-ready",
                               "requested_months": config["scope"]["months"],
                               "archives": [{"month": config["scope"]["months"][0], "status": "ok",
                                             "path": str(raw), "source": "provided-local-archive"}],
                               "scope_validation": "local archive caller-declared; dates and user membership are retained for audit"}
            else:
                acquisition = collect_archives(config["scope"]["username"], config["scope"]["months"],
                                               root / "raw", args.user_agent)
                acquisition["mode"] = "external-API-including-conditional-cache-check"
            write_json(run / "acquisition.json", acquisition)
            paths = [Path(entry["path"]) for entry in acquisition["archives"]
                     if entry["status"] in {"ok", "not_modified"}]
            failures = [entry for entry in acquisition["archives"]
                        if entry["status"] not in {"ok", "not_modified"}]
        with timers.stage("normalization_and_split"):
            games, active, decisions, normalized = normalize_inputs(paths, salt)
            game_lookup = {g.revision_id: g for g in active}
            roles = {actor: "case_study"}
            split = build_split_manifest(games, roles, {})
            write_json(run / "split.json", split)
            write_records(run / "games.jsonl", games)
            write_records(run / "decisions.jsonl", decisions)
            write_json(run / "normalization.json", normalized)
        with timers.stage("situations_and_sampling"):
            target_decisions = [d for d in decisions if d.actor == actor]
            observations = [o for d in target_decisions
                            for o in detect_situations(game_lookup[d.revision_id], d, config["situations"])]
            selected, probability = sample_decisions(decisions, {g.revision_id for g in active if g.status == "ok"},
                                                    actor, config["scope"]["max_label_decisions"], config["seed"])
            write_records(run / "situations.jsonl", observations)
            sampling = {"seed": config["seed"], "method": config["scope"]["sampling"],
                        "population": sum(d.actor == actor and game_lookup[d.revision_id].status == "ok"
                                          for d in decisions),
                        "sample_count": len(selected), "selection_probability": probability,
                        "selected": [{"revision_id": d.revision_id, "ply": d.ply} for d in selected],
                        "not_a_population_cohort": True}
            write_json(run / "sampling.json", sampling)
        labels, engines = {}, {}
        for key in ("reference", "candidate"):
            labels[key] = []
            if selected:
                with timers.stage(key + "_engine_startup"):
                    evaluator = EngineEvaluator(args.stockfish, config["evaluation"][key],
                                                cache_dir=root / "engine_cache")
                    evaluator.__enter__()
                try:
                    with timers.stage(key + "_engine_assessment"):
                        labels[key] = [evaluator.assess(game_lookup[d.revision_id], d,
                                                       selection_probability=probability) for d in selected]
                        engines[key] = evaluator.metadata
                finally:
                    with timers.stage(key + "_engine_shutdown"):
                        evaluator.__exit__(None, None, None)
            write_records(run / (key + "_assessments.jsonl"), labels[key])
        with timers.stage("report_and_expert_export"):
            scope = {"platform": config["scope"]["platform"], "months": config["scope"]["months"],
                     "purpose": config["scope"]["purpose"], "history_scope": config["scope"]["history_scope"],
                     "requested_archives": len(config["scope"]["months"]),
                     "successful_archives": len(paths), "failed_archives": len(failures),
                     "normalization": normalized, "sampling": sampling,
                     "clock_before_observed": sum(d.clock_before is not None for d in target_decisions),
                     "target_decisions": len(target_decisions), "engine_policies": config["evaluation"],
                     "situations": SITUATION_CAPABILITIES, "adoption": config["adoption"]}
            report = build_report(active, decisions, labels["reference"], observations, actor,
                                  {**config["report"], "seed": config["seed"]}, scope)
            write_json(run / "report.json", report)
            comparison = compare_assessments(labels["reference"], labels["candidate"])
            write_json(run / "engine_comparison.json", comparison)
            write_records(run / "expert_review.jsonl", ({"revision_id": d.revision_id, "ply": d.ply,
                          "initial_fen": game_lookup[d.revision_id].initial_fen,
                          "moves": game_lookup[d.revision_id].moves, "decision": asdict(d),
                          "reviewer": None, "opportunity": None, "action_quality": None,
                          "evidence": None, "rubric_version": "expert-rubric-v1"} for d in selected))
            write_json(run / "engines.json", engines)
        with timers.stage("artifact_checksums"):
            inputs = {str(path): file_hash(path) for path in paths}
            artifacts = {str(path.relative_to(run)): file_hash(path) for path in sorted(run.iterdir()) if path.is_file()}
        failed_labels = sum(a.status != "ok" for rows in labels.values() for a in rows)
        status = ("input_incomplete" if failures else "no_eligible_decisions" if not selected
                  else "labels_incomplete" if failed_labels else "completed_pilot")
        # End-to-end interval includes report JSON save, both engines and provenance; final bookkeeping follows it.
        manifest = {"schema_version": SCHEMA_VERSION, "experiment_id": config["experiment_id"],
                    "run_id": run_id, "status": status, "config_hash": stable_hash(config),
                    "input_sha256": inputs, "artifact_sha256": artifacts, "seed": config["seed"],
                    "timing": timers.snapshot(), "failed_labels": failed_labels,
                    "adoption_status": "blocked", "production_changed": False}
        write_json(run / "run.json", manifest)
        return run, 0 if status == "completed_pilot" else 2
    except Exception as error:
        # Terminal boundary: retain failed experiments, then propagate; never substitute results.
        write_json(run / "failure.json", {"status": "failed", "type": type(error).__name__,
                                         "error": str(error), "timing": timers.snapshot()})
        print(f"Failed experiment retained at {run}", file=sys.stderr)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    pilot = commands.add_parser("pilot", help="One-month P1 case study, E0/E1 labels and B0 report")
    pilot.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    pilot.add_argument("--stockfish", required=True)
    pilot.add_argument("--artifacts", type=Path, default=Path(".artifacts/player_analysis"))
    pilot.add_argument("--raw-archive", type=Path, help="Use a local Chess.com JSON month instead of fetching")
    pilot.add_argument("--user-agent", default="Foresight-offline-research/0.1")
    ingest = commands.add_parser("ingest", help="Acquire declared months serially, recording every failure")
    ingest.add_argument("--username", required=True)
    ingest.add_argument("--months", nargs="+", required=True)
    ingest.add_argument("--artifacts", type=Path, default=Path(".artifacts/player_analysis"))
    ingest.add_argument("--user-agent", default="Foresight-offline-research/0.1")
    args = parser.parse_args(argv)
    previous_umask = os.umask(0o077)
    try:
        if args.command == "pilot":
            run, status = run_pilot(args)
            print(json.dumps({"run_directory": str(run), "exit_status": status}))
            return status
        result = collect_archives(args.username, args.months, args.artifacts.resolve() / "raw", args.user_agent)
        print(json.dumps(result, ensure_ascii=False))
        return 0 if all(a["status"] in {"ok", "not_modified"} for a in result["archives"]) else 2
    finally:
        os.umask(previous_umask)


if __name__ == "__main__":
    raise SystemExit(main())
