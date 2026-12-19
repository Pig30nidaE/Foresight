"""Offline ECO names and exact book positions for Chess and Arena.

The bundled eco_book.json contains the a–e opening tables curated by
https://github.com/lichess-org/chess-openings (CC0 1.0, public domain).
This is application data, not a runtime cache or an Explorer snapshot.
"""

from __future__ import annotations

import json
import logging
from functools import cache
from pathlib import Path

import chess

logger = logging.getLogger(__name__)
_BOOK_PATH = Path(__file__).with_name("eco_book.json")
_by_eco: dict[str, dict] = {}
_by_epd: dict[str, dict] = {}
# An unnamed position reached through different parents has no unambiguous label.
_book_parent: dict[str, str | None] = {}


@cache
def cached_rows() -> list[dict]:
    """Read-only book in source order, including transpositions and named variations."""
    with _BOOK_PATH.open(encoding="utf-8") as book:
        return json.load(book)["rows"]


def _normalize_epd(epd: str) -> str:
    return " ".join(epd.split(maxsplit=4)[:4])


def _build_indexes(rows: list[dict]) -> None:
    # Most variations share the same first several moves. Parse each edge once,
    # keeping exact positions distinct from their nearest display labels.
    transitions: dict[tuple[str, str], tuple[chess.Move, str]] = {}
    by_eco: dict[str, dict] = {}
    by_epd: dict[str, dict] = {}
    book_parent: dict[str, str | None] = {}
    for row in rows:
        board = chess.Board()
        key = ""
        for san in row["pgn"].split():
            if san.endswith("."):
                continue
            edge = (key, san)
            if edge in transitions:
                move, key = transitions[edge]
                board.push(move)
            else:
                move = board.push_san(san)
                child = board.epd()
                transitions[edge] = move, child
                if book_parent.setdefault(child, key) != key:
                    book_parent[child] = None
                key = child

        eco = row["eco"]
        if eco not in by_eco:
            by_eco[eco] = {field: row[field] for field in ("name", "pgn", "uci", "epd")}
        if key not in by_epd:
            by_epd[key] = {field: row[field] for field in ("eco", "name", "uci")}
    _by_eco.update(by_eco)
    _by_epd.update(by_epd)
    _book_parent.update(book_parent)


async def load_opening_db() -> int:
    """Index the local book once per process; never download or rewrite it."""
    if not _by_eco:
        try:
            rows = cached_rows()
            _build_indexes(rows)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            cached_rows.cache_clear()
            logger.warning("Local ECO book unavailable: %s", exc)
            return 0
    return len(_by_eco)


def get_name_by_eco(eco: str) -> str | None:
    entry = _by_eco.get(eco)
    return entry["name"] if entry else None


def get_entry_by_eco(eco: str) -> dict | None:
    return _by_eco.get(eco)


def get_entry_by_epd(epd: str) -> dict | None:
    return _by_epd.get(_normalize_epd(epd))


def opening_label(fen: str, *, starting_position: bool = False) -> dict[str, str] | None:
    """Display name only. Never widen the exact-position match used for engine grading."""
    key = _normalize_epd(fen)
    if starting_position and key not in _by_epd:
        visited = set()
        while key and key not in visited and key not in _by_epd:
            visited.add(key)
            key = _book_parent.get(key)
    entry = _by_epd.get(key)
    return {"eco": entry["eco"], "name": entry["name"]} if entry else None


def is_loaded() -> bool:
    return bool(_by_eco)


def stats() -> dict:
    return {"eco_count": len(_by_eco), "position_count": len(_by_epd)}


ECO_FAMILY_NAMES: dict[str, str] = {
    "A": "A — Flank & Irregular Openings",
    "B": "B — Semi-Open Games (1.e4)",
    "C": "C — Open Games (1.e4 e5)",
    "D": "D — Closed & Semi-Closed Games",
    "E": "E — Indian Defences (1.d4 Nf6)",
}
