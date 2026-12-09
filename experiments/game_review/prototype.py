#!/usr/bin/env python3
"""Loopback-only playground for the production game-review model."""
from __future__ import annotations

import argparse
import asyncio
from contextlib import asynccontextmanager
import json
import logging
from pathlib import Path
import shutil
import sys
import threading
import time
from typing import AsyncIterator

import anyio
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import FileResponse, JSONResponse, StreamingResponse
import uvicorn

ROOT = Path(__file__).resolve().parents[2]
EXAMPLES_FILE = ROOT / ".artifacts/game_review/prototype-examples.json"
sys.path.insert(0, str(ROOT / "backend"))
from app.core.config import settings
from app.ml import game_analyzer as model
from app.ml.review_engine_pool import ReviewEnginePool
from app.shared.services import opening_db

logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if shutil.which(model.STOCKFISH_PATH) is None:
        raise RuntimeError("Stockfish not found. Run sh backend/scripts/build-stockfish.sh first.")
    if not await opening_db.load_opening_db():
        raise RuntimeError("Could not load the opening database.")
    app.state.review_lock = asyncio.Lock()
    pool = ReviewEnginePool(settings.STOCKFISH_REVIEW_IDLE_SECONDS)
    app.state.engine_pool = pool
    try:
        yield
    finally:
        pool.close()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])


class ReviewRequest(BaseModel):
    pgn: str = Field(min_length=1, max_length=model.MAX_PGN_LENGTH)
    stockfish_depth: int = model.DEFAULT_REVIEW_DEPTH


@app.get("/")
async def index():
    return FileResponse(Path(__file__).with_name("prototype.html"), headers={"Cache-Control": "no-store"})


@app.get("/api/model")
async def model_info():
    return {
        "policy_version": model.REVIEW_POLICY_VERSION,
        "wdl_model": model.WDL_MODEL,
        "depths": model.REVIEW_DEPTHS,
        "default_depth": model.DEFAULT_REVIEW_DEPTH,
        "preview_depth": model.PREVIEW_DEPTH,
        "max_pgn_length": model.MAX_PGN_LENGTH,
        "max_game_plies": model.MAX_GAME_PLIES,
        "threads": settings.STOCKFISH_THREADS,
        "hash_mb": settings.STOCKFISH_HASH_MB,
        "workers": settings.STOCKFISH_REVIEW_WORKERS,
        "max_nodes": settings.STOCKFISH_REVIEW_MAX_NODES,
    }


@app.get("/api/examples")
async def examples():
    headers = {"Cache-Control": "no-store"}
    if not EXAMPLES_FILE.is_file():
        return JSONResponse({"games": []}, headers=headers)
    return FileResponse(EXAMPLES_FILE, media_type="application/json", headers=headers)


def _summary(player: model.PlayerAnalysisResult) -> dict:
    return {
        "username": player.username, "color": player.color,
        "total_moves": player.total_moves, "accuracy": player.accuracy,
        "avg_cp_loss": player.avg_cp_loss, "tier_counts": player.tier_counts,
        "tier_percentages": player.tier_percentages,
        "unclassified_moves": player.unclassified_moves,
    }


def _result_event(kind: str, result: model.BothPlayersAnalysisResult, started: float) -> dict:
    return {
        "type": kind, "depth": result.depth, "engine": result.engine,
        "policy_version": model.REVIEW_POLICY_VERSION, "wdl_model": model.WDL_MODEL,
        "nodes_budget": result.nodes_budget, "elapsed_seconds": round(time.perf_counter() - started, 3),
        "white": _summary(result.white_analysis), "black": _summary(result.black_analysis),
        "opening": result.opening,
    }


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


async def _review_events(request: Request, body: ReviewRequest) -> AsyncIterator[str]:
    lock = request.app.state.review_lock
    if lock.locked():
        yield _sse({"type": "error", "message": "다른 리뷰가 진행 또는 정리 중입니다. 잠시 후 다시 실행하세요."})
        return

    async with lock:
        loop = asyncio.get_running_loop()
        events: asyncio.Queue[dict | None] = asyncio.Queue()
        stop = threading.Event()

        def emit(event: dict | None) -> None:
            loop.call_soon_threadsafe(events.put_nowait, event)

        def run() -> None:
            started = time.perf_counter()
            try:
                result = model.analyze_game_streaming(
                    body.pgn, stockfish_depth=body.stockfish_depth,
                    on_init=lambda data: emit({"type": "init", **data}),
                    on_phase=lambda phase, depth: emit({"type": "phase", "phase": phase, "depth": depth}),
                    on_move=lambda data: emit({"type": "move", "data": data}),
                    on_preview=lambda data: emit(_result_event("preview_complete", data, started)),
                    cancel_event=stop, engine_pool=request.app.state.engine_pool,
                )
                if result is not None:
                    emit(_result_event("complete", result, started))
            except ValueError as exc:
                emit({"type": "error", "message": str(exc)})
            except Exception as exc:
                logger.exception("Local game review failed")
                emit({"type": "error", "message": f"리뷰 실행 실패 ({type(exc).__name__}). 터미널 로그를 확인하세요."})
            finally:
                emit(None)

        worker = asyncio.create_task(asyncio.to_thread(run))
        try:
            while not await request.is_disconnected():
                try:
                    event = await asyncio.wait_for(events.get(), timeout=0.5)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                if event is None:
                    break
                yield _sse(event)
        finally:
            stop.set()
            # Do not free the slot while the cancelled review still owns engines.
            with anyio.CancelScope(shield=True):
                await asyncio.shield(worker)


@app.post("/api/review")
async def review(request: Request, body: ReviewRequest):
    if body.stockfish_depth not in model.REVIEW_DEPTHS:
        raise HTTPException(422, "Unsupported review depth")
    return StreamingResponse(
        _review_events(request, body), media_type="text/event-stream",
        headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    uvicorn.run(app, host="127.0.0.1", port=args.port)
