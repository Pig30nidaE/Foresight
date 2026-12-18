"""Search every named line of the local ECO book, not just the 500 root codes."""
from functools import lru_cache
from itertools import chain, islice
import re
import unicodedata

import chess

from app.shared.services import opening_db

# A b followed by a rank begins the next move, not a bishop promotion.
_UCI = re.compile(r"[a-h][1-8][a-h][1-8](?:[qrbn](?![1-8]))?")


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
    tokens = _UCI.findall(query)
    if tokens and "".join(tokens) == "".join(query.split()):
        board = chess.Board()
        try:
            query = board.variation_san([chess.Move.from_uci(move) for move in tokens])
        except ValueError:
            return {"items": [], "total": 0}
    needle = _normalize(query)
    book = _book()
    if not needle:
        return {"items": [entry[3] for entry in book[offset:offset + limit]], "total": len(book)}

    exact, prefix, other = [], [], []
    for name, moves, eco, row in book:
        if needle not in name and needle not in moves and not eco.startswith(needle):
            continue
        if needle == name or needle == moves or needle == eco:
            exact.append(row)
        elif name.startswith(needle) or moves.startswith(needle) or eco.startswith(needle):
            prefix.append(row)
        else:
            other.append(row)
    page = islice(chain(exact, prefix, other), offset, offset + limit)
    return {"items": list(page), "total": len(exact) + len(prefix) + len(other)}
