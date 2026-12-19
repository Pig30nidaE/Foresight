"""Search every named line of the local ECO book, not just the 500 root codes."""
from functools import lru_cache
import re
import unicodedata

import chess

from app.shared.services import opening_db


def _normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.casefold())
    return re.sub(r"[\W_]+", "", re.sub(r"\d+\.+", "", text))


@lru_cache(maxsize=1)
def _book() -> list[tuple[str, str, str, dict]]:
    lines = []
    for row in opening_db.cached_rows():
        pgn = row["pgn"]
        if not pgn:
            continue
        item = {k: row[k] for k in ("eco", "name", "pgn")}
        lines.append((_normalize(item["name"]), _normalize(pgn), item["eco"].lower(), item))
    # Broad name or move searches should lead with the shortest relevant lines.
    lines.sort(key=lambda r: (len(r[1]), r[0]))
    return lines


def search_openings(query: str, offset: int, limit: int) -> dict:
    query = query.strip()
    if re.fullmatch(r"(?:[a-h][1-8][a-h][1-8][qrbn]?\s*)+", query):
        board = chess.Board()
        try:
            query = board.variation_san([chess.Move.from_uci(m) for m in re.findall(r"[a-h][1-8][a-h][1-8][qrbn]?", query)])
        except ValueError:
            return {"items": [], "total": 0}
    needle = _normalize(query)
    exact, prefix, other = [], [], []
    for name, moves, eco, row in _book():
        if needle in (name, moves, eco):
            exact.append(row)
        elif name.startswith(needle) or moves.startswith(needle) or eco.startswith(needle):
            prefix.append(row)
        elif needle in name or needle in moves:
            other.append(row)
    exact.extend(prefix)
    exact.extend(other)
    return {"items": exact[offset:offset + limit], "total": len(exact)}
