#!/usr/bin/env python3
"""Save the latest ten playable Chess.com Rapid games for the local prototype."""
from __future__ import annotations

import argparse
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
from app.ml.game_analyzer import MAX_GAME_PLIES, MAX_PGN_LENGTH

EXAMPLE_COUNT = 10
PGN_HEADERS = {"Event", "Site", "Date", "Round", "White", "Black", "Result", "UTCDate", "UTCTime",
               "WhiteElo", "BlackElo", "TimeControl", "ECO", "Opening", "Variation", "SetUp", "FEN"}


def _fetch_json(url: str, username: str) -> dict:
    headers = {"User-Agent": f"Foresight local review (Chess.com username: {username})", "Accept": "application/json"}
    with urlopen(Request(url, headers=headers), timeout=20) as response:
        return json.load(response)


def _example(raw: dict, username: str) -> dict | None:
    white, black = raw.get("white"), raw.get("black")
    if not all(isinstance(side, dict) and isinstance(side.get("username"), str) for side in (white, black)):
        return None
    if white["username"].casefold() == username:
        color, player, opponent = "white", white, black
    elif black["username"].casefold() == username:
        color, player, opponent = "black", black, white
    else:
        return None

    pgn = raw.get("pgn")
    url = raw.get("url", "")
    end_time = raw.get("end_time")
    if (not isinstance(pgn, str) or not pgn.strip() or not isinstance(url, str)
            or not re.fullmatch(r"https://www\.chess\.com/game/live/\d+/?", url)
            or not isinstance(end_time, int)):
        return None
    game = chess.pgn.read_game(io.StringIO(pgn))
    if game is None or game.errors or game.headers.get("Result") not in ("1-0", "0-1", "1/2-1/2"):
        return None
    if any(game.headers.get(name, "").casefold() != side["username"].casefold()
           for name, side in (("White", white), ("Black", black))):
        return None
    board = game.board()
    if board.uci_variant != "chess" or board.chess960 or not board.is_valid():
        return None
    plies = sum(1 for _ in game.mainline_moves())
    if not 1 <= plies <= MAX_GAME_PLIES:
        return None

    result = game.headers["Result"]
    outcome = "draw" if result == "1/2-1/2" else "win" if (result == "1-0") == (color == "white") else "loss"
    for name in list(game.headers):
        if name not in PGN_HEADERS:
            del game.headers[name]
    game.headers["Site"] = url
    text = game.accept(chess.pgn.StringExporter(headers=True, variations=False, comments=False))
    if len(text) > MAX_PGN_LENGTH:
        return None
    return {"url": url, "end_time": end_time, "color": color, "result": outcome,
            "opponent": opponent["username"], "rating": player.get("rating"),
            "opponent_rating": opponent.get("rating"), "time_control": raw.get("time_control"),
            "rated": raw.get("rated"), "plies": plies, "pgn": text}


def fetch_examples(username: str) -> dict:
    username = username.casefold()
    if not re.fullmatch(r"[a-z0-9_-]{1,50}", username):
        raise ValueError("Invalid Chess.com username")
    prefix = f"https://api.chess.com/pub/player/{username}/games/"
    index = _fetch_json(prefix + "archives", username)["archives"]
    archives = sorted({url for url in index if isinstance(url, str) and url.startswith(prefix)
                       and re.fullmatch(r"\d{4}/(0[1-9]|1[0-2])", url[len(prefix):])}, reverse=True)
    games: list[dict] = []
    seen: set[str] = set()
    skipped = 0
    for archive in archives:
        monthly = _fetch_json(archive, username)["games"]
        for raw in sorted(monthly, key=lambda item: item.get("end_time") or 0, reverse=True):
            if raw.get("time_class") != "rapid" or raw.get("rules") != "chess":
                continue
            url = raw.get("url")
            if isinstance(url, str) and url.rstrip("/") in seen:
                continue
            example = _example(raw, username)
            if example is None:
                skipped += 1
                continue
            seen.add(example["url"].rstrip("/"))
            games.append(example)
            if len(games) == EXAMPLE_COUNT:
                break
        if len(games) == EXAMPLE_COUNT:
            break
    if len(games) != EXAMPLE_COUNT:
        raise ValueError(f"Found only {len(games)} playable Rapid games for {username}")
    games.sort(key=lambda game: game["end_time"], reverse=True)
    return {"platform": "Chess.com", "username": username, "time_class": "rapid",
            "fetched_at": datetime.now(timezone.utc).isoformat(), "skipped_unreviewable": skipped, "games": games}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("username", help="Chess.com username")
    args = parser.parse_args()
    examples = fetch_examples(args.username)
    EXAMPLES_FILE.parent.mkdir(parents=True, exist_ok=True)
    temporary = EXAMPLES_FILE.with_suffix(".tmp")
    temporary.write_text(json.dumps(examples, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    temporary.replace(EXAMPLES_FILE)
    print(f"Saved {len(examples['games'])} Rapid examples for {examples['username']} to {EXAMPLES_FILE.relative_to(ROOT)}")
    for game in examples["games"]:
        date = datetime.fromtimestamp(game["end_time"], timezone.utc).isoformat()
        print(f"{date} {game['result']:4} {game['color']:5} vs {game['opponent']} ({game['plies']} plies)")
    if examples["skipped_unreviewable"]:
        print(f"Skipped {examples['skipped_unreviewable']} unreviewable Rapid games")


if __name__ == "__main__":
    main()
