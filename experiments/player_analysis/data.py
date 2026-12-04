"""Private, serial Chess.com ingestion and conservative PGN normalization."""
from __future__ import annotations

import hashlib
import io
import json
import math
import os
import re
import tempfile
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Iterable, Iterator
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import chess
import chess.pgn

from .contracts import DecisionRecord, GameRevision, pseudonym, stable_hash

_USER = re.compile(r"[A-Za-z0-9_-]{1,50}\Z")
_MONTH = re.compile(r"(\d{4})/(0[1-9]|1[0-2])\Z")
_GAME_URL = re.compile(r"https?://(?:www\.)?chess\.com/game/(live|daily)/(\d+)/?(?:\?.*)?\Z", re.I)
_CLOCK = re.compile(r"\[%(clk|emt)\s+(\d+):(\d{2}):(\d{2}(?:\.\d+)?)\s*\]", re.I)
# python-chess's token regex deliberately leaves SAN check/mate suffixes out.
_MOVETEXT_TOKEN = re.compile(
    "(?:" + chess.pgn.MOVETEXT_REGEX.pattern + r")[+#]?",
    chess.pgn.MOVETEXT_REGEX.flags,
)


def _atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".tmp-")
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(data)
        os.replace(name, path)
    finally:
        if os.path.exists(name):
            os.unlink(name)


def _json_write(path: Path, value: object) -> None:
    _atomic(path, json.dumps(value, sort_keys=True, indent=2, allow_nan=False).encode())


def _valid_archive(data: bytes) -> bool:
    try:
        value = json.loads(data)
        return isinstance(value, dict) and isinstance(value.get("games"), list)
    except (ValueError, UnicodeDecodeError):
        return False


def _retry_delay(value: str | None, attempt: int) -> float:
    if value:
        try:
            delay = float(value)
        except ValueError:
            try:
                delay = max(0.0, (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds())
            except (ValueError, TypeError, OverflowError):
                delay = -1
        if math.isfinite(delay) and delay >= 0:
            return delay
    return min(2 ** (attempt - 1), 30)


def collect_archives(username: str, months: list[str], output_dir: Path, user_agent: str) -> dict:
    if not _USER.fullmatch(username) or not user_agent.strip():
        raise ValueError("invalid username or empty user agent")
    if len(set(months)) != len(months) or any(not _MONTH.fullmatch(month) or int(month[:4]) < 1 for month in months):
        raise ValueError("months must be unique YYYY/MM values")
    output_dir = Path(output_dir)
    manifest_path = output_dir / "manifest.json"
    manifest = {"username": username, "months": list(months), "archives": []}
    for month in months:
        year, number = month.split("/")
        path = output_dir / username.casefold() / year / f"{number}.json"
        metadata_path = path.with_suffix(".meta.json")
        url = f"https://api.chess.com/pub/player/{username}/games/{month}"
        entry = {"month": month, "url": url, "status": "failed", "path": None,
                 "error": None, "attempts": 0, "errors": [], "http_status": None,
                 "etag": None, "last_modified": None, "retry_after_seconds": None}
        try:
            cached = path.read_bytes()
            valid_cache = _valid_archive(cached)
        except OSError:
            valid_cache = False
        try:
            metadata = json.loads(metadata_path.read_text()) if valid_cache else {}
            if not isinstance(metadata, dict) or metadata.get("url") != url or metadata.get("sha256") != hashlib.sha256(cached).hexdigest():
                metadata = {}
        except (OSError, ValueError):
            metadata = {}
        headers = {"User-Agent": user_agent, "Accept": "application/json"}
        if metadata.get("etag"):
            headers["If-None-Match"] = metadata["etag"]
        if metadata.get("last_modified"):
            headers["If-Modified-Since"] = metadata["last_modified"]
        for attempt in range(1, 4):
            entry["attempts"] = attempt
            try:
                with urlopen(Request(url, headers=headers), timeout=20) as response:
                    status = response.status
                    entry["http_status"] = status
                    if status != 200:
                        raise ValueError(f"unexpected HTTP status {status}")
                    data = response.read()
                    if not _valid_archive(data):
                        raise ValueError("invalid archive JSON")
                    etag = response.headers.get("ETag")
                    modified = response.headers.get("Last-Modified")
                    _atomic(path, data)
                    _json_write(metadata_path, {"url": url, "sha256": hashlib.sha256(data).hexdigest(), "etag": etag, "last_modified": modified})
                    entry.update(status="ok", path=str(path), etag=etag, last_modified=modified)
                    break
            except HTTPError as exc:
                entry["http_status"] = exc.code
                if exc.code == 304 and valid_cache and metadata:
                    entry.update(status="not_modified", path=str(path), etag=metadata.get("etag"), last_modified=metadata.get("last_modified"))
                    break
                message = f"HTTP {exc.code}" + (" without valid cache" if exc.code == 304 else "")
                entry["errors"].append(message)
                if exc.code in (429, 500, 502, 503, 504):
                    delay = _retry_delay(exc.headers.get("Retry-After"), attempt)
                    if delay > 30:
                        entry["retry_after_seconds"] = delay
                        entry["error"] = f"{message}; retry deferred: Retry-After exceeds 30 seconds"
                        break
                    if attempt < 3:
                        time.sleep(delay)
                        continue
                entry["error"] = message
                break
            except (URLError, TimeoutError, OSError, ValueError) as exc:
                message = str(exc)
                entry["errors"].append(message)
                entry["error"] = message
                break
        manifest["archives"].append(entry)
        _json_write(manifest_path, manifest)
    if not months:
        _json_write(manifest_path, manifest)
    return manifest


def _utc(value: object) -> str | None:
    try:
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            dt = datetime.fromtimestamp(value, timezone.utc)
        elif isinstance(value, str):
            dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                return None
            dt = dt.astimezone(timezone.utc)
        else:
            return None
        return dt.isoformat().replace("+00:00", "Z")
    except (ValueError, OverflowError, OSError):
        return None


def _comments(comment: str) -> dict[str, float]:
    result = {}
    for kind, hours, minutes, seconds in _CLOCK.findall(comment):
        if int(minutes) < 60 and float(seconds) < 60:
            result[kind.lower()] = int(hours) * 3600 + int(minutes) * 60 + float(seconds)
    return result


def normalize_game(raw: dict, source: str, salt: str) -> tuple[GameRevision, list[DecisionRecord]]:
    pgn = raw.get("pgn") if isinstance(raw.get("pgn"), str) else ""
    digest = hashlib.sha256(pgn.encode()).hexdigest()
    match = _GAME_URL.fullmatch(str(raw.get("url", "")))
    game_id = f"{match.group(1).lower()}/{match.group(2)}" if match else "unknown-" + stable_hash(raw)
    revision = stable_hash({"platform": "chess.com", "game_id": game_id, "pgn_sha256": digest})
    issues = []
    if not match:
        issues.append("invalid_source_game_url")
    try:
        game = chess.pgn.read_game(io.StringIO(pgn))
    except (ValueError, IndexError):
        game = None
    if game is None:
        game = chess.pgn.Game()
        issues.append("missing_or_invalid_pgn")
    if game.errors:
        issues.append("pgn_parse_error")
    headers = game.headers
    variant = str(raw.get("rules") or headers.get("Variant", "standard")).lower()
    supported = variant in ("chess", "standard", "normal") and headers.get("Variant", "Standard").lower() in ("standard", "chess", "normal")
    if not supported:
        issues.append("unsupported_variant")
    try:
        board = game.board()
        initial_fen = board.fen(en_passant="fen")
    except (ValueError, IndexError):
        board = chess.Board()
        initial_fen = board.fen(en_passant="fen")
        issues.append("invalid_initial_position")
    if not board.is_valid():
        issues.append("invalid_initial_position")
    players = {}
    ratings = {}
    for color, header in (("white", "White"), ("black", "Black")):
        info = raw.get(color) if isinstance(raw.get(color), dict) else {}
        name = info.get("username") or headers.get(header)
        players[color] = pseudonym(str(name), salt) if name and name != "?" else ""
        rating = info.get("rating", headers.get(header + "Elo"))
        try:
            ratings[color] = int(rating) if rating not in (None, "?", "") else None
        except (ValueError, TypeError):
            ratings[color] = None
    control = str(raw.get("time_control") or headers.get("TimeControl", "?"))
    tc = re.fullmatch(r"(\d+)(?:\+(\d+))?", control)
    # Chess.com PubAPI simple base+increment is Fischer; other sources remain unknown.
    verified = bool(tc and source.lower().startswith("chess.com"))
    base = float(tc.group(1)) if tc else None
    inc = float(tc.group(2) or 0) if verified else None
    rule = "chess.com_simple_fischer" if verified else "unknown_or_complex"
    custom = initial_fen != chess.Board().fen(en_passant="fen") or headers.get("SetUp") == "1"
    clocks = {"white": base if verified and not custom else None, "black": base if verified and not custom else None}
    decisions = []
    moves = []
    node = game
    if supported and "invalid_initial_position" not in issues:
        while node.variations:
            node = node.variations[0]
            move = node.move
            if move not in board.legal_moves:
                issues.append("illegal_move")
                break
            color = "white" if board.turn else "black"
            annotations = _comments(node.comment)
            after = annotations.get("clk")
            before = clocks[color]
            elapsed = before + inc - after if before is not None and after is not None and inc is not None else None
            status = "reconstructed" if elapsed is not None else "unknown"
            clock_source = "chess.com_simple_fischer_clk" if verified else "raw_clk_rule_unknown"
            if elapsed is None and "emt" in annotations:
                elapsed = annotations["emt"]
                status = "annotated"
                clock_source = "pgn_emt"
            if elapsed is not None and elapsed < 0:
                issues.append(f"negative_elapsed_ply_{len(moves) + 1}")
                status = "inconsistent"
            if clock_source == "chess.com_simple_fischer_clk" and elapsed is not None and before is not None and after is not None and "emt" in annotations and abs(elapsed - annotations["emt"]) > 0.1:
                issues.append(f"elapsed_annotation_conflict_ply_{len(moves) + 1}")
                status = "inconsistent"
            decisions.append(DecisionRecord(revision, len(moves) + 1, players[color], color,
                                            board.fen(en_passant="fen"), move.uci(), before, after,
                                            elapsed, status, clock_source))
            clocks[color] = None if status == "inconsistent" else after
            moves.append(move.uci())
            board.push(move)
    result = headers.get("Result", "*")
    if result not in ("1-0", "0-1", "1/2-1/2"):
        result = "*"
        issues.append("unknown_result")
    # A header alone cannot prove the movetext was complete.
    movetext = re.sub(r"(?m)^\s*\[.*?\]\s*$", "", pgn)
    movetext = re.sub(r"\{[^}]*\}|;[^\n]*", "", movetext)
    endings = re.findall(r"(?<!\S)(1-0|0-1|1/2-1/2|\*)(?!\S)", movetext)
    # python-chess intentionally skips unrecognized text; do not treat that as
    # proof of a complete game. Move numbers are not part of its token regex.
    residue = _MOVETEXT_TOKEN.sub("", movetext)
    residue = re.sub(r"\d+\s*\.+", "", residue)
    if residue.strip():
        issues.append("unrecognized_movetext")
    if not endings or endings[-1] != result or result == "*" or game.errors or "unrecognized_movetext" in issues:
        issues.append("partial_or_inconsistent_pgn")
        result = "*"
    start = _utc(raw.get("start_time"))
    if start is None:
        try:
            start = datetime.strptime(headers.get("UTCDate", "") + " " + headers.get("UTCTime", ""), "%Y.%m.%d %H:%M:%S").replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")
        except ValueError:
            pass
    status = "excluded" if not supported else ("partial" if any(x in issues for x in ("missing_or_invalid_pgn", "pgn_parse_error", "invalid_initial_position", "illegal_move", "partial_or_inconsistent_pgn", "invalid_source_game_url")) else "ok")
    record = GameRevision("chess.com", game_id, revision, digest, initial_fen, start, _utc(raw.get("end_time")), players["white"], players["black"], ratings["white"], ratings["black"], control, base, inc, rule, result, headers.get("Termination"), variant, source, tuple(moves), status, tuple(dict.fromkeys(issues)))
    return record, decisions


def normalize_archive(path: Path, salt: str) -> Iterator[tuple[GameRevision, list[DecisionRecord]]]:
    with Path(path).open(encoding="utf-8") as stream:
        archive = json.load(stream)
    if not isinstance(archive, dict) or not isinstance(archive.get("games"), list):
        raise ValueError("invalid archive JSON")
    for game in archive["games"]:
        if not isinstance(game, dict):
            raise ValueError("invalid game in archive")
        yield normalize_game(game, "chess.com:" + str(path), salt)


def build_split_manifest(games: Iterable[GameRevision], user_roles: dict[str, str], cutoffs: dict[str, str]) -> dict:
    allowed = {"train", "development", "test", "case_study"}
    if any(role not in allowed for role in user_roles.values()):
        raise ValueError("invalid user role")
    grouped = {}
    for game in games:
        grouped.setdefault((game.platform, game.source_game_id), []).append(game)
    entries = []
    for (platform, game_id), revisions in sorted(grouped.items()):
        participants = {(g.white, g.black) for g in revisions}
        metadata = {(g.started_at, g.ended_at, g.white_rating, g.black_rating,
                     g.initial_fen, g.time_control, g.result, g.variant) for g in revisions}
        roles = {user_roles[p] for pair in participants for p in pair if p in user_roles}
        partition, reason = "excluded", None
        if len(participants) != 1 or len(metadata) != 1:
            reason = "revision_metadata_conflict"
        elif any(g.status != "ok" for g in revisions):
            reason = "incomplete_or_unsupported_game"
        elif "case_study" in roles:
            partition = "case_study"
        elif "development" in roles and "test" in roles:
            reason = "mixed_development_test"
        elif roles & {"development", "test"}:
            role = "test" if "test" in roles else "development"
            held = [p for p in next(iter(participants)) if user_roles.get(p) == role]
            start = _utc(revisions[0].started_at)
            end = _utc(revisions[0].ended_at)
            boundaries = [_utc(cutoffs.get(p)) for p in held]
            if not start or any(not x for x in boundaries):
                reason = "missing_time_or_cutoff"
            else:
                start_time = datetime.fromisoformat(start.replace("Z", "+00:00"))
                end_time = datetime.fromisoformat(end.replace("Z", "+00:00")) if end else None
                if end_time is not None and end_time < start_time:
                    reason = "inconsistent_game_times"
                else:
                    sides = set()
                    for cutoff in boundaries:
                        boundary = datetime.fromisoformat(cutoff.replace("Z", "+00:00"))
                        if start_time > boundary:
                            sides.add("query")
                        elif end_time is None:
                            sides.add("missing_end")
                        elif end_time < boundary:
                            sides.add("support")
                        else:
                            sides.add("crossing_or_equal")
                    if "missing_end" in sides:
                        reason = "missing_time_or_cutoff"
                    elif len(sides) != 1 or "crossing_or_equal" in sides:
                        reason = "ambiguous_or_equal_cutoff"
                    else:
                        partition = role + "_" + sides.pop()
        elif "train" in roles:
            partition = "train"
        else:
            reason = "no_assigned_user"
        entries.append({"platform": platform, "source_game_id": game_id, "revision_ids": sorted({g.revision_id for g in revisions}), "partition": partition, "reason": reason})
    return {"unit": "canonical_source_game", "games": entries}
