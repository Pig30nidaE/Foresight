"""Frozen convenience cohort and leakage-resistant, bounded decision sampling."""
from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import asdict
from datetime import datetime
import hashlib
import json
from pathlib import Path
import random
import sqlite3
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .contracts import DecisionRecord, GameRevision, pseudonym, stable_hash
from .data import _atomic, _json_write, _utc, collect_archives, normalize_archive
from .features import predecision_features


def build_cohort(config: dict, output_dir: Path, salt: str, user_agent: str) -> dict:
    if not salt or not user_agent.strip():
        raise ValueError("salt and user agent are required")
    cfg = config["cohort"]
    if len(cfg["roles_per_country"]) != cfg["users_per_country"]:
        raise ValueError("roles_per_country must match users_per_country")
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    manifest_path = output_dir / "cohort.json"
    config_hash = stable_hash(config)
    salt_identity = pseudonym("__cohort_salt_identity__", salt)
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        if (not manifest.get("selection_frozen") or manifest.get("config_hash") != config_hash
                or manifest.get("salt_identity") != salt_identity
                or any(u["actor"] != pseudonym(u["username"], salt) for u in manifest["users"])):
            raise ValueError("frozen cohort configuration or salt mismatch")
    else:
        manifest = _freeze_cohort(config, output_dir, salt, user_agent, config_hash, salt_identity)
    for user in manifest["users"]:
        if user["role"] != "test":
            acquisition = collect_archives(user["username"], cfg["months"], output_dir / "archives" / user["actor"], user_agent)
            if user["archives"]:
                user.setdefault("acquisition_history", []).append(user["archives"])
            user["archives"] = acquisition["archives"]
            _json_write(manifest_path, manifest)
    return manifest


def _freeze_cohort(config, output_dir, salt, user_agent, config_hash, salt_identity):
    cfg = config["cohort"]
    rng = random.Random(config["seed"])
    reserved = {name.casefold() for name in cfg["reserved_users"]}
    seen = set(reserved)
    frames, users, gaps = [], [], []
    for country in cfg["countries"]:
        url = cfg["source"].format(country=country)
        entry = {"country": country, "url": url, "status": "failed", "http_status": None, "error": None, "path": None, "sha256": None}
        try:
            with urlopen(Request(url, headers={"User-Agent": user_agent, "Accept": "application/json"}), timeout=20) as response:
                entry["http_status"] = response.status
                raw = response.read()
                path = output_dir / "frames" / (country + ".json")
                _atomic(path, raw)
                entry.update(path=str(path), sha256=hashlib.sha256(raw).hexdigest())
                if response.status != 200:
                    raise ValueError(f"HTTP {response.status}")
                payload = json.loads(raw)
                if not isinstance(payload, dict) or not isinstance(payload.get("players"), list) or any(not isinstance(x, str) for x in payload["players"]):
                    raise ValueError("invalid country frame")
                # Sort before sampling so server list ordering does not affect reproducibility.
                candidates = sorted({x.casefold() for x in payload["players"] if x.casefold() not in seen})
                chosen = rng.sample(candidates, min(cfg["users_per_country"], len(candidates)))
                for name, role in zip(chosen, cfg["roles_per_country"]):
                    users.append({"username": name, "actor": pseudonym(name, salt), "role": role, "country": country, "archives": []})
                    seen.add(name)
                entry.update(status="ok", frame_count=len(payload["players"]), eligible_count=len(candidates), selected_count=len(chosen))
                if len(chosen) < cfg["users_per_country"]:
                    gaps.append({"country": country, "reason": "insufficient_unique_users", "missing": cfg["users_per_country"] - len(chosen)})
        except HTTPError as exc:
            raw = exc.read()
            path = output_dir / "frames" / (country + ".http-error")
            _atomic(path, raw)
            entry.update(http_status=exc.code, error=f"HTTP {exc.code}", path=str(path), sha256=hashlib.sha256(raw).hexdigest())
        except (URLError, TimeoutError, OSError, ValueError, UnicodeDecodeError) as exc:
            entry["error"] = str(exc)
        if entry["status"] != "ok":
            gaps.append({"country": country, "reason": "frame_failure", "missing": cfg["users_per_country"]})
        frames.append(entry)
    manifest_path = output_dir / "cohort.json"
    manifest = {"users": users, "frames": frames, "gaps": gaps, "seed": config["seed"],
                "population_claim": cfg["population_claim"], "reserved_users": cfg["reserved_users"],
                "reserved_actor_ids": sorted(pseudonym(name, salt) for name in cfg["reserved_users"]),
                "manifest_path": str(manifest_path), "selection_frozen": True,
                "config_hash": config_hash, "salt_identity": salt_identity}
    _json_write(manifest_path, manifest)
    return manifest


def _partition(games, roles, reserved, cfg):
    participants = {(g.white, g.black) for g in games}
    metadata = {(g.started_at, g.ended_at, g.white_rating, g.black_rating, g.initial_fen, g.time_control, g.result, g.variant) for g in games}
    all_actors = {p for pair in participants for p in pair}
    involved = {roles[p] for p in all_actors if p in roles}
    if all_actors & reserved:
        return "excluded", "reserved_participant"
    if len(participants) != 1 or len(metadata) != 1:
        return "excluded", "revision_metadata_conflict"
    if len({g.revision_id for g in games}) != 1:
        return "excluded", "multiple_revisions"
    game = games[0]
    if game.status != "ok":
        return "excluded", "incomplete_or_unsupported_game"
    start, end = _utc(game.started_at), _utc(game.ended_at)
    if not start or not end:
        return "excluded", "missing_game_time"
    start, end = datetime.fromisoformat(start.replace("Z", "+00:00")), datetime.fromisoformat(end.replace("Z", "+00:00"))
    if end < start:
        return "excluded", "inconsistent_game_times"
    if "test" in involved:
        return "excluded", "sealed_test_participant"
    if {"calibration", "development"} <= involved:
        return "excluded", "mixed_calibration_development"
    held = involved & {"calibration", "development"}
    if held:
        role = next(iter(held))
        before = datetime.fromisoformat(_utc(cfg["support_before"]).replace("Z", "+00:00"))
        after = datetime.fromisoformat(_utc(cfg["query_after"]).replace("Z", "+00:00"))
        if end < before:
            return role + "_support", None
        if start > after:
            return role + "_query", None
        return "excluded", "ambiguous_or_equal_cutoff"
    if "train" in involved:
        return "train", None
    return "excluded", "no_assigned_user"


def _time_class(game):
    if game.clock_rule != "chess.com_simple_fischer" or game.base_seconds is None or game.increment_seconds is None:
        return "unknown"
    seconds = game.base_seconds + 40 * game.increment_seconds
    return "bullet" if seconds < 180 else "blitz" if seconds < 600 else "rapid" if seconds < 3600 else "other"


def _band(rating, boundaries):
    if rating is None:
        return "missing"
    for low, high in zip(boundaries, boundaries[1:]):
        if low <= rating < high:
            return f"{low}-{high}"
    return "outside"


def prepare_decisions(cohort_manifest: dict, salt: str, output_dir: Path, config: dict) -> dict:
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    users = cohort_manifest["users"]
    roles = {u["actor"]: u["role"] for u in users}
    reserved = {pseudonym(name, salt) for name in config["cohort"]["reserved_users"]}
    cap = config["sampling"]["max_decisions_per_actor_partition"]
    if cap < 1:
        raise ValueError("sampling cap must be positive")
    paths = {key: output_dir / name for key, name in (("games_path", "games.jsonl"), ("decisions_path", "decisions.jsonl"), ("rows_path", "unlabeled_rows.jsonl"), ("split_path", "split.json"), ("quality_path", "quality.json"))}
    # SQLite bounds memory by one archive/game and retains all conflicting revisions for audit.
    db = sqlite3.connect("")
    db.execute("CREATE TABLE revisions (game_id TEXT, revision TEXT, content_hash TEXT, game TEXT, decisions TEXT, PRIMARY KEY(game_id, revision, content_hash))")
    db.execute("CREATE TABLE history (actor TEXT, game_id TEXT, ended_at TEXT)")
    db.execute("CREATE INDEX history_actor_end ON history(actor, ended_at)")
    inputs, failures = [], []
    for user in users:
        if user["role"] == "test":
            continue
        for archive in user["archives"]:
            if archive.get("status") not in ("ok", "not_modified") or not archive.get("path"):
                failures.append({"actor": user["actor"], **archive})
                continue
            path = Path(archive["path"])
            db.execute("SAVEPOINT archive")
            try:
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                inputs.append({"actor": user["actor"], "month": archive["month"], "path": str(path), "sha256": digest})
                for game, decisions in normalize_archive(path, salt):
                    record = asdict(game)
                    # Source paths differ for the same game acquired from both sides.
                    identity = {k: v for k, v in record.items() if k != "source"}
                    db.execute("INSERT OR IGNORE INTO revisions VALUES (?, ?, ?, ?, ?)", (game.source_game_id, game.revision_id, stable_hash(identity), json.dumps(record), json.dumps([asdict(d) for d in decisions])))
                db.execute("RELEASE archive")
            except (OSError, ValueError, TypeError) as exc:
                db.execute("ROLLBACK TO archive")
                db.execute("RELEASE archive")
                failures.append({"actor": user["actor"], "month": archive.get("month"), "path": str(path), "error": str(exc)})
    db.commit()
    counts, distributions, reservoirs, totals, entries = Counter(), defaultdict(Counter), defaultdict(list), Counter(), []
    seed = config["seed"]
    with paths["games_path"].open("w", encoding="utf-8") as out:
        ids = db.execute("SELECT DISTINCT game_id FROM revisions ORDER BY game_id")
        for (game_id,) in ids:
            records = db.execute("SELECT game, decisions FROM revisions WHERE game_id=? ORDER BY revision, content_hash", (game_id,)).fetchall()
            games = [GameRevision(**json.loads(record)) for record, _ in records]
            partition, reason = _partition(games, roles, reserved, config["cohort"])
            entries.append({"source_game_id": game_id, "revision_ids": sorted({g.revision_id for g in games}), "partition": partition, "reason": reason})
            counts["canonical_games"] += 1
            counts["revisions"] += len(games)
            counts["partition:" + partition] += 1
            if reason:
                counts["excluded:" + reason] += 1
            for (record, _), game in zip(records, games):
                out.write(record + "\n")
                distributions["status"][game.status] += 1
                distributions["time_class"][_time_class(game)] += 1
                distributions["increment"]["missing" if game.increment_seconds is None else str(game.increment_seconds)] += 1
                distributions["history_plies"][str(len(game.moves))] += 1
                for rating in (game.white_rating, game.black_rating):
                    distributions["rating_band"][_band(rating, config["sampling"]["rating_bands"])] += 1
                for issue in game.issues:
                    distributions["issues"][issue] += 1
            if reason not in ("reserved_participant", "sealed_test_participant") and len(games) == 1 and games[0].status == "ok" and _utc(games[0].started_at) and _utc(games[0].ended_at) and _utc(games[0].ended_at) >= _utc(games[0].started_at):
                for actor in (games[0].white, games[0].black):
                    if actor in roles:
                        db.execute("INSERT INTO history VALUES (?, ?, ?)", (actor, game_id, _utc(games[0].ended_at)))
            if partition == "excluded":
                continue
            game = games[0]
            tc = _time_class(game)
            if tc not in config["sampling"]["required_time_classes"]:
                counts["excluded:unsupported_time_control"] += 1
                counts["partition:" + partition] -= 1
                counts["partition:excluded"] += 1
                entries[-1].update(partition="excluded", reason="unsupported_time_control")
                continue
            for raw in json.loads(records[0][1]):
                decision = DecisionRecord(**raw)
                role = roles.get(decision.actor)
                if role is None or (partition == "train" and role != "train") or (partition != "train" and role != partition.split("_")[0]):
                    continue
                key = (decision.actor, partition)
                totals[key] += 1
                rank = stable_hash([seed, decision.revision_id, decision.ply, decision.actor])
                item = (rank, game, decision, role)
                bucket = reservoirs[key]
                if len(bucket) < cap:
                    bucket.append(item)
                    bucket.sort(key=lambda x: x[0])
                elif rank < bucket[-1][0]:
                    bucket[-1] = item
                    bucket.sort(key=lambda x: x[0])
    selected = 0
    with paths["decisions_path"].open("w", encoding="utf-8") as decisions_out, paths["rows_path"].open("w", encoding="utf-8") as rows_out:
        for key in sorted(reservoirs):
            for _, game, decision, role in reservoirs[key]:
                row = {"row_id": stable_hash([decision.revision_id, decision.ply, decision.actor]), "revision_id": decision.revision_id,
                       "source_game_id": game.source_game_id, "actor": decision.actor, "partition": key[1], "role": role,
                       "participant_roles": {actor: roles[actor] for actor in (game.white, game.black) if actor in roles},
                       "participant_actors": [game.white, game.black], "increment_seconds": game.increment_seconds,
                       "ended_at": game.ended_at,
                       "history_games": db.execute("SELECT COUNT(*) FROM history WHERE actor=? AND ended_at<?", (decision.actor, _utc(game.started_at))).fetchone()[0],
                       "ply": decision.ply, "features": predecision_features(game, decision, config), "label": None,
                       "selection_probability": len(reservoirs[key]) / totals[key], "before_fen": decision.before_fen,
                       "actual_uci": decision.actual_uci, "started_at": game.started_at, "time_class": _time_class(game),
                       "rating_band": _band(game.white_rating if decision.color == "white" else game.black_rating, config["sampling"]["rating_bands"])}
                decisions_out.write(json.dumps(asdict(decision), sort_keys=True) + "\n")
                rows_out.write(json.dumps(row, sort_keys=True) + "\n")
                selected += 1
    db.close()
    split = {"unit": "canonical_source_game", "games": entries}
    _json_write(paths["split_path"], split)
    quality = {"counts": dict(counts), "distributions": {k: dict(v) for k, v in distributions.items()},
               "eligible_decisions": {f"{a}:{p}": n for (a, p), n in totals.items()}, "selected_decisions": selected,
               "users_without_eligible_decisions": [u["actor"] for u in users if u["role"] != "test" and not any(a == u["actor"] for a, _ in totals)],
               "missing_time_classes": sorted(set(config["sampling"]["required_time_classes"]) - set(distributions["time_class"])),
               "missing_rating_bands": [f"{lo}-{hi}" for lo, hi in zip(config["sampling"]["rating_bands"], config["sampling"]["rating_bands"][1:]) if not distributions["rating_band"][f"{lo}-{hi}"]],
               "inputs": inputs, "source_failures": failures, "cohort_gaps": cohort_manifest.get("gaps", []),
               "population_claim": cohort_manifest.get("population_claim"), "sampling_cap": cap}
    _json_write(paths["quality_path"], quality)
    return {**{k: str(v) for k, v in paths.items()}, "summary": quality}
