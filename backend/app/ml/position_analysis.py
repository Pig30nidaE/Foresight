"""One bounded MultiPV search for the interactive analysis board."""
from __future__ import annotations

import os
import threading

import chess
import chess.engine

from app.core.config import settings
from app.ml.game_analyzer import STOCKFISH_PATH
from app.ml.review_engine import ReviewEngine
from app.ml.review_engine_pool import ReviewEnginePool, review_engine_key


def position_board(fen: str) -> chess.Board:
    parts = fen.split()
    if len(parts) != 6 or not all(s.isascii() and s.isdigit() and len(s) <= 6 for s in parts[4:]):
        raise ValueError("Invalid FEN")
    board = chess.Board(fen)
    if not board.is_valid() or int(parts[5]) < 1 or "~" in fen:
        raise ValueError("Invalid standard chess position")
    return board


def _variation(board: chess.Board, info: chess.engine.InfoDict) -> dict:
    score = info["score"].white()
    line = board.copy(stack=False)
    san = []
    for move in info["pv"][:8]:
        san.append(line.san(move))
        line.push(move)
    return {"cp": score.score(), "mate": score.mate(), "moves": san}


def analyse_position(board: chess.Board, cancel: threading.Event, pool: ReviewEnginePool | None) -> dict | None:
    if cancel.is_set():
        return None
    if board.is_game_over():
        return {"engine": None, "depth": 0, "lines": [], "result": board.result()}

    threads, hash_mb = settings.STOCKFISH_THREADS, settings.STOCKFISH_HASH_MB
    capacity = min(settings.STOCKFISH_REVIEW_WORKERS, max(1, (os.cpu_count() or 1) // threads))
    key = review_engine_key(STOCKFISH_PATH, threads, hash_mb, capacity)
    idle = pool.take(key, 1) if pool else []
    engine = idle[0] if idle else ReviewEngine.popen_uci(STOCKFISH_PATH, timeout=3.0)
    ready = False
    try:
        if not idle:
            engine.configure({"Threads": threads, "Hash": hash_mb, "UCI_ShowWDL": True})
        count = min(3, board.legal_moves.count())
        depth = 0
        current: dict[int, chess.engine.InfoDict] = {}
        complete: list[chess.engine.InfoDict] = []

        def collect(info: chess.engine.InfoDict) -> bool:
            nonlocal depth, complete
            if cancel.is_set():
                return True
            if not info.get("pv") or "score" not in info or info.get("upperbound") or info.get("lowerbound"):
                return False
            # A time/node limit can interrupt an iteration between two root moves.
            # Never show mixed depths or duplicate PVs from a changed ordering.
            slot = info.get("multipv", 1)
            if slot == 1:
                current.clear()
            current[slot] = info
            if len(current) == count and all(row["depth"] == info["depth"] for row in current.values()):
                depth = info["depth"]
                complete = [current[n] for n in range(1, count + 1)]
            return False

        if not cancel.is_set():
            # UCI's own bounds cover normal play; close a hung subprocess even
            # if it ignores stop and never sends bestmove.
            watchdog = threading.Timer(4, engine.close)
            watchdog.start()
            try:
                limit = chess.engine.Limit(depth=15, time=0.8, nodes=min(450_000, settings.STOCKFISH_REVIEW_MAX_NODES))
                engine.collect_pv_infos(board, limit, multipv=count, game=object(), root_moves=None, on_info=collect)
            finally:
                watchdog.cancel()
        ready = True
        if cancel.is_set():
            return None
        if not complete:
            raise chess.engine.EngineError("No complete variation returned")
        return {"engine": engine.id["name"], "depth": depth, "lines": [_variation(board, info) for info in complete]}
    finally:
        if ready and pool is not None:
            pool.release(key, [engine], capacity)
        else:
            engine.close()
