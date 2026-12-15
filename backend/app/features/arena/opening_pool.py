"""A ranked draw from recorded Lichess Explorer catalog positions."""

import json
import random
from functools import lru_cache
from pathlib import Path

import chess

from app.shared.services import opening_db


_SNAPSHOT = Path(__file__).resolve().parents[3] / "data/opening_tier_cache/opening_tier_latest.json"
_BUCKETS = {f"{rating}|{speed}" for rating in (1000, 1400, 1800, 2200, 2500)
            for speed in ("bullet", "blitz", "rapid", "classical")}


class OpeningPoolUnavailable(ValueError):
    pass


def _attach_lines(ranked: list[dict]) -> None:
    # ECO codes overlap. Only an exact move-order prefix extends the drawn opening.
    book = opening_db.cached_rows()
    for opening in ranked:
        root = opening["moves"]
        prefix = chess.Board().variation_san(map(chess.Move.from_uci, root)) + " "
        lines = {}
        for row in book:
            pgn = row["pgn"]
            if not pgn.startswith(prefix) or "#" in pgn:
                continue
            san = tuple(token for token in pgn.split() if not token.endswith("."))
            if max(5, len(root) + 2) <= len(san) <= 16:
                lines[san] = {"name": row["name"], "eco": row["eco"], "san": san}
        if not lines:
            raise ValueError(f"No ECO continuation for {opening['name']}")
        # Prefer 5–8 full moves. Some openings only have shorter named continuations.
        long_lines = [line for san, line in lines.items() if len(san) >= 10]
        opening["lines"] = long_lines if len(long_lines) >= 2 else list(lines.values())


def popular_top30() -> list[dict]:
    """Rank recorded positions across disjoint rating/speed buckets.

    Counts are only those present in the snapshot; some buckets have fewer
    records. Positions overlap, so one game may contribute to several entries.
    """
    try:
        return _load_pool(_SNAPSHOT, _SNAPSHOT.stat().st_mtime_ns)
    except (OSError, ValueError, TypeError, KeyError, AttributeError) as exc:
        raise OpeningPoolUnavailable(f"Popular opening pool unavailable: {exc}") from exc


@lru_cache(maxsize=1)
def _load_pool(path: Path, _mtime_ns: int) -> list[dict]:
    snapshot = json.loads(path.read_text(encoding="utf-8"))
    since, until = snapshot["since"], snapshot["until"]
    buckets = snapshot["rolling_openings"]
    if not isinstance(since, str) or not since or not isinstance(until, str) or not until:
        raise ValueError("missing snapshot dates")
    if not isinstance(buckets, dict) or not _BUCKETS.issubset(buckets):
        raise ValueError("missing rating or speed buckets")
    totals = {}
    epds = {}
    for bucket in sorted(_BUCKETS):
        records = buckets[bucket]
        if not isinstance(records, dict) or not records:
            raise ValueError(f"missing opening records for {bucket}")
        positions = {}
        for record in records.values():
            eco, name, moves = record["eco"], record["name"], record["moves"]
            counts = [record[key] for key in ("white_wins", "draws", "black_wins")]
            if not isinstance(eco, str) or not eco or not isinstance(name, str) or not name:
                raise ValueError("missing opening identity")
            if any(type(count) is not int or count < 0 for count in counts) or sum(counts) <= 0:
                raise ValueError("invalid game counts")
            if not isinstance(moves, list) or not moves:
                raise ValueError(f"missing moves for {name}")
            key = tuple(moves)
            if key not in epds:
                board = chess.Board()
                for uci in moves:
                    move = chess.Move.from_uci(uci)
                    if move not in board.legal_moves or board.is_game_over(claim_draw=True):
                        raise ValueError(f"illegal moves for {name}")
                    board.push(move)
                if board.is_game_over(claim_draw=True):
                    raise ValueError(f"finished position for {name}")
                epds[key] = board.epd()
            position = epds[key]
            item = {"eco": eco, "name": name, "games": sum(counts), "moves": moves}
            # Do not add duplicate observations of the same position in a bucket.
            if position not in positions or item["games"] > positions[position]["games"]:
                positions[position] = item
        for position, item in positions.items():
            if position not in totals:
                totals[position] = item
            else:
                totals[position]["games"] += item["games"]
    ranked = sorted(totals.values(), key=lambda item: (-item["games"], item["eco"], item["name"], item["moves"]))[:30]
    if len(ranked) != 30:
        raise ValueError("fewer than 30 recorded openings")
    for rank, item in enumerate(ranked, 1):
        item.update(rank=rank, since=since, until=until)
    _attach_lines(ranked)
    return ranked


def draw_opening() -> tuple[list[str], dict]:
    opening = random.choice(popular_top30())
    line = random.choice(opening["lines"])
    board = chess.Board()
    try:
        moves = [board.push_san(san).uci() for san in line["san"]]
    except ValueError as exc:
        raise OpeningPoolUnavailable(f"Invalid ECO line: {line['name']}") from exc
    if board.is_game_over(claim_draw=True):
        raise OpeningPoolUnavailable(f"Finished ECO line: {line['name']}")
    metadata = {key: opening[key] for key in ("name", "eco", "games", "rank", "since", "until")}
    metadata["line"] = {"name": line["name"], "eco": line["eco"]}
    return moves, metadata
