#!/usr/bin/env python3
"""Save the latest ten Chess.com Rapid games with a confirmed Brilliant move."""
from __future__ import annotations

import argparse
import asyncio
from collections.abc import Callable
from datetime import datetime, timezone
import io
import json
from pathlib import Path
import re
import sys
from urllib.request import Request, urlopen

import chess.pgn

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES_FILE = ROOT / ".artifacts/game_review/prototype-examples.json"
sys.path.insert(0, str(ROOT / "backend"))
from app.core.config import settings
from app.ml import game_analyzer as model
from app.ml.review_engine_pool import ReviewEnginePool
from app.shared.services import opening_db

EXAMPLE_COUNT = 10
PGN_HEADERS = {"Event", "Site", "Date", "Round", "White", "Black", "Result", "UTCDate", "UTCTime",
               "WhiteElo", "BlackElo", "TimeControl", "ECO", "Opening", "Variation", "SetUp", "FEN"}


def _fetch_json(url: str) -> dict:
    headers = {"User-Agent": "Foresight local game review (Chess.com public games)", "Accept": "application/json"}
    with urlopen(Request(url, headers=headers), timeout=20) as response:
        return json.load(response)


def reviewable_game(pgn: str | None, username: str, url: str, white: str, black: str,
                    white_rating: int | None, black_rating: int | None) -> dict | None:
    """Validate the actual main line and derive the result from the searched player's side."""
    if not pgn or not white or not black:
        return None
    if white.casefold() == username:
        color, opponent, rating, opponent_rating = "white", black, white_rating, black_rating
    elif black.casefold() == username:
        color, opponent, rating, opponent_rating = "black", white, black_rating, white_rating
    else:
        return None
    game = chess.pgn.read_game(io.StringIO(pgn))
    if game is None or game.errors or game.headers.get("Result") not in ("1-0", "0-1", "1/2-1/2"):
        return None
    if any(game.headers.get(name, "").casefold() != side.casefold()
           for name, side in (("White", white), ("Black", black))):
        return None
    board = game.board()
    if board.uci_variant != "chess" or board.chess960 or not board.is_valid():
        return None
    plies = sum(1 for _ in game.mainline_moves())
    if not 1 <= plies <= model.MAX_GAME_PLIES:
        return None

    result = game.headers["Result"]
    outcome = "draw" if result == "1/2-1/2" else "win" if (result == "1-0") == (color == "white") else "loss"
    for name in list(game.headers):
        if name not in PGN_HEADERS:
            del game.headers[name]
    game.headers["Site"] = url
    text = game.accept(chess.pgn.StringExporter(headers=True, variations=False, comments=False))
    if len(text) > model.MAX_PGN_LENGTH:
        return None
    # The Lichess service preserves each actual speed in the PGN Event even
    # when the export's perfType is a comma-separated list.
    speed = game.headers.get("Event", "").removeprefix("Lichess ")
    return {"url": url, "time_class": speed, "color": color, "result": outcome, "opponent": opponent, "rating": rating,
            "opponent_rating": opponent_rating, "time_control": game.headers.get("TimeControl"),
            "plies": plies, "pgn": text}


def _example(raw: dict, username: str) -> dict | None:
    white, black = raw.get("white"), raw.get("black")
    if not all(isinstance(side, dict) and isinstance(side.get("username"), str) for side in (white, black)):
        return None
    url = raw.get("url")
    if (not isinstance(url, str) or not re.fullmatch(r"https://www\.chess\.com/game/live/\d+/?", url)
            or not isinstance(raw.get("end_time"), int) or not isinstance(raw.get("pgn"), str)):
        return None
    game = reviewable_game(raw["pgn"], username, url, white["username"], black["username"],
                           white.get("rating"), black.get("rating"))
    if game:
        game.update(end_time=raw["end_time"], rated=raw.get("rated"), time_class=raw["time_class"],
                    time_control=raw.get("time_control"))
    return game


def fetch_chesscom_games(username: str, time_class: str, count: int, archive_limit: int | None = None,
                         *, accept: Callable[[dict], bool] | None = None) -> dict:
    username = username.casefold()
    if not re.fullmatch(r"[a-z0-9_-]{1,50}", username):
        raise ValueError("Invalid Chess.com username")
    prefix = f"https://api.chess.com/pub/player/{username}/games/"
    index = _fetch_json(prefix + "archives")["archives"]
    archives = sorted({url for url in index if isinstance(url, str) and url.startswith(prefix)
                       and re.fullmatch(r"\d{4}/(0[1-9]|1[0-2])", url[len(prefix):])}, reverse=True)
    games: list[dict] = []
    seen: set[str] = set()
    skipped = 0
    speeds = {"bullet", "blitz", "rapid"} if time_class == "all" else {time_class}
    for archive in archives[:archive_limit]:
        monthly = _fetch_json(archive)["games"]
        for raw in sorted(monthly, key=lambda item: item.get("end_time") or 0, reverse=True):
            if raw.get("time_class") not in speeds or raw.get("rules") != "chess":
                continue
            url = raw.get("url")
            if isinstance(url, str) and url.rstrip("/") in seen:
                continue
            example = _example(raw, username)
            if example is None:
                skipped += 1
                continue
            seen.add(example["url"].rstrip("/"))
            if accept is not None and not accept(example):
                continue
            games.append(example)
            if len(games) == count:
                break
        if len(games) == count:
            break
    games.sort(key=lambda game: game["end_time"], reverse=True)
    return {"platform": "Chess.com", "username": username, "time_class": time_class,
            "fetched_at": datetime.now(timezone.utc).isoformat(), "skipped_unreviewable": skipped, "games": games}


def fetch_examples(username: str) -> dict:
    if not asyncio.run(opening_db.load_opening_db()):
        raise RuntimeError("Could not load the opening database.")
    pool = ReviewEnginePool(settings.STOCKFISH_REVIEW_IDLE_SECONDS)
    checked = matched = 0

    def has_brilliant(game: dict) -> bool:
        nonlocal checked, matched
        review = model.analyze_game_streaming(game["pgn"], engine_pool=pool)
        # Only the completed refinement counts, never annotations or preview grades.
        moves = sorted((move for side in (review.white_analysis, review.black_analysis)
                        for move in side.analyzed_moves
                        if move.tier == model.MoveGrade.BRILLIANT),
                       key=lambda move: move.halfmove)
        checked += 1
        if not moves:
            print(f"Checked {checked}: no Brilliant ({game['plies']} plies)", flush=True)
            return False
        game["brilliants"] = [
            f"{move.move_number}{'.' if move.color == 'white' else '...'}{move.san}!!" for move in moves
        ]
        matched += 1
        print(f"Checked {checked}: {matched}/{EXAMPLE_COUNT} {game['url']} {', '.join(game['brilliants'])}", flush=True)
        return True

    try:
        data = fetch_chesscom_games(username, "rapid", EXAMPLE_COUNT, accept=has_brilliant)
    finally:
        pool.close()
    if matched != EXAMPLE_COUNT:
        raise ValueError(f"Found only {matched} Rapid games with a Brilliant for {username}; examples not replaced")
    data.update(policy_version=model.REVIEW_POLICY_VERSION, depth=model.DEFAULT_REVIEW_DEPTH, checked=checked)
    return data


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("username", help="Chess.com username")
    args = parser.parse_args()
    examples = fetch_examples(args.username)
    EXAMPLES_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = EXAMPLES_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps(examples, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(EXAMPLES_FILE)
    print(f"Saved {len(examples['games'])} Brilliant examples for {examples['username']} to {EXAMPLES_FILE.relative_to(ROOT)}")
    for game in examples["games"]:
        date = datetime.fromtimestamp(game["end_time"], timezone.utc).isoformat()
        print(f"{date} {game['result']:4} {game['color']:5} vs {game['opponent']} ({game['plies']} plies)")
    if examples["skipped_unreviewable"]:
        print(f"Skipped {examples['skipped_unreviewable']} unreviewable Rapid games")


if __name__ == "__main__":
    main()
