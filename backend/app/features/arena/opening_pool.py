"""Draw from the latest operator-published Lichess Explorer ranks, entirely offline.

popular_top30.json freezes the repository's 2026-04-06 snapshot. Counts sum
20 disjoint rating/speed buckets, taking the largest observation per EPD in
each bucket. Positions overlap; these are not counts of distinct games.
"""

import json
import logging
import random
import re
from collections.abc import Iterator
from datetime import date
from functools import lru_cache
from pathlib import Path

import chess

from app.core.config import settings
from app.shared.services import opening_db


_SNAPSHOT = Path(__file__).with_name("popular_top30.json")
PUBLISHED_PATH = settings.opening_tier_cache_dir / _SNAPSHOT.name
logger = logging.getLogger(__name__)
_last_published: tuple[Path, list[dict]] | None = None


class OpeningPoolUnavailable(ValueError):
    pass


@lru_cache(maxsize=1)
def _load_pool(path: Path, _version: tuple[int, int] | None) -> list[dict]:
    with path.open(encoding="utf-8") as source:
        snapshot = json.load(source)
    ranked = snapshot["openings"]
    if not isinstance(ranked, list) or len(ranked) != 30:
        raise ValueError("expected 30 recorded openings")
    since, until = snapshot["since"], snapshot["until"]
    if date.fromisoformat(since) > date.fromisoformat(until):
        raise ValueError("reversed opening period")
    # Validate each published position once per file version, without loading
    # the ECO continuations for the other 29 choices at draw time.
    seen = set()
    for rank, opening in enumerate(ranked, 1):
        moves = opening["moves"]
        if (not isinstance(moves, list) or not 1 <= len(moves) <= 14
                or type(opening["games"]) is not int or opening["games"] <= 0
                or not isinstance(opening["name"], str) or not opening["name"].strip()
                or not re.fullmatch(r"[A-E][0-9]{2}", opening["eco"])):
            raise ValueError(f"invalid opening at rank {rank}")
        board = chess.Board()
        for move in moves:
            if not isinstance(move, str) or not board.push_uci(move):
                raise ValueError(f"invalid move at rank {rank}")
        position = board.epd()
        if position in seen or board.is_game_over():
            raise ValueError(f"duplicate or finished position at rank {rank}")
        seen.add(position)
        opening.update(rank=rank, since=since, until=until)
    return ranked


def popular_top30() -> list[dict]:
    """A same-directory atomic replace is visible even across API processes."""
    global _last_published
    try:
        try:
            stat = PUBLISHED_PATH.stat()
        except FileNotFoundError:
            return _load_pool(_SNAPSHOT, None)
        try:
            pool = _load_pool(PUBLISHED_PATH, (stat.st_ino, stat.st_mtime_ns))
        except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
            logger.warning("Published opening pool unavailable, retaining last good pool: %s", exc)
            if _last_published is not None and _last_published[0] == PUBLISHED_PATH:
                return _last_published[1]
            return _load_pool(_SNAPSHOT, None)
        _last_published = (PUBLISHED_PATH, pool)
        return pool
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        raise OpeningPoolUnavailable(f"Popular opening pool unavailable: {exc}") from exc


def _candidate_lines(root: tuple[str, ...]) -> Iterator[dict]:
    # ECO codes and positions can overlap. Require the exact move order,
    # including a token boundary after the last SAN move in the root.
    prefix = chess.Board().variation_san(map(chess.Move.from_uci, root)) + " "
    minimum = max(5, len(root) + 2)
    for row in opening_db.cached_rows():
        pgn = row["pgn"]
        if not pgn.startswith(prefix) or "#" in pgn:
            continue
        san = tuple(token for token in pgn.split() if not token.endswith("."))
        if minimum <= len(san) <= 16:
            yield {"name": row["name"], "eco": row["eco"], "san": san}


def has_continuation(moves: list[str]) -> bool:
    """Exclude unplayable catalog roots before collection, without warming the draw cache."""
    return next(_candidate_lines(tuple(moves)), None) is not None


@lru_cache(maxsize=30)
def _continuations(root: tuple[str, ...]) -> list[dict]:
    lines = {line["san"]: line for line in _candidate_lines(root)}
    if not lines:
        raise ValueError(f"No ECO continuation for {' '.join(root)}")
    # Prefer 5–8 full moves unless that would leave fewer than two choices.
    preferred = [line for san, line in lines.items() if len(san) >= 10]
    return preferred if len(preferred) >= 2 else list(lines.values())


def draw_opening() -> tuple[list[str], dict]:
    opening = random.choice(popular_top30())
    try:
        line = random.choice(_continuations(tuple(opening["moves"])))
        metadata = {key: opening[key] for key in ("name", "eco", "games", "rank", "since", "until")}
        metadata["line"] = {"name": line["name"], "eco": line["eco"]}
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        raise OpeningPoolUnavailable(f"Popular opening pool unavailable: {exc}") from exc

    board = chess.Board()
    try:
        moves = [board.push_san(san).uci() for san in line["san"]]
    except ValueError as exc:
        raise OpeningPoolUnavailable(f"Invalid ECO line: {line['name']}") from exc
    if "0000" in moves or board.is_game_over(claim_draw=True):
        raise OpeningPoolUnavailable(f"Unplayable ECO line: {line['name']}")
    return moves, metadata
