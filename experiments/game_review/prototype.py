#!/usr/bin/env python3
"""Loopback-only playground for the production game-review model."""
from __future__ import annotations

import argparse
import asyncio
from contextlib import asynccontextmanager
import json
import logging
from pathlib import Path
import re
import shutil
import sys
import threading
import time
from typing import AsyncIterator, Literal
from urllib.error import HTTPError, URLError

import anyio
import httpx
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel, Field
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.responses import FileResponse, JSONResponse, StreamingResponse
import uvicorn

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "backend"), str(ROOT)]
from app.core.config import settings
from app.ml import game_analyzer as model
from app.ml.review_engine_pool import ReviewEnginePool
from app.shared.services import opening_db
from app.models.schemas import Platform
from app.shared.services.lichess import LichessRateLimitedError, LichessService
from experiments.game_review.prototype_examples import EXAMPLE_COUNT, EXAMPLES_FILE, fetch_chesscom_games, reviewable_game

GAME_COUNT = 20
ARCHIVE_LIMIT = 6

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
    if EXAMPLES_FILE.is_file():
        data = json.loads(EXAMPLES_FILE.read_text(encoding="utf-8"))
        if (data.get("policy_version") == model.REVIEW_POLICY_VERSION and data.get("depth") == model.DEFAULT_REVIEW_DEPTH
                and len(data["games"]) == EXAMPLE_COUNT and all(game.get("brilliants") for game in data["games"])):
            return JSONResponse(data, headers=headers)
    return JSONResponse({"games": []}, headers=headers)


async def _lichess_games(username: str, time_class: str) -> dict:
    # Limit even the mixed list to standard chess, not variants such as Chess960.
    speeds = "bullet,blitz,rapid,classical" if time_class == "all" else time_class
    recent = await LichessService().get_recent_games(username, max_games=GAME_COUNT, perf_type=speeds)
    games = []
    skipped = 0
    for item in recent:
        game = reviewable_game(item.pgn, username, item.url, item.white, item.black,
                               item.rating_white, item.rating_black)
        if not game:
            skipped += 1
            continue
        game["played_at"] = item.played_at
        games.append(game)
        if len(games) == GAME_COUNT:
            break
    return {"platform": "Lichess", "username": username, "time_class": time_class,
            "skipped_unreviewable": skipped, "games": games}


@app.get("/api/games")
async def player_games(platform: Platform, username: str,
                       time_class: Literal["all", "rapid", "blitz", "bullet", "classical"] = "all"):
    username = username.strip().lower()
    if not re.fullmatch(r"[a-z0-9_-]{1,50}", username):
        raise HTTPException(422, "사용자명은 영문, 숫자, 밑줄, 하이픈으로 입력하세요.")
    if platform == Platform.chessdotcom and time_class == "classical":
        raise HTTPException(422, "클래시컬은 Lichess에서만 선택할 수 있습니다.")
    try:
        async with asyncio.timeout(30):
            if platform == Platform.chessdotcom:
                data = await asyncio.to_thread(fetch_chesscom_games, username, time_class, GAME_COUNT, ARCHIVE_LIMIT)
            else:
                data = await _lichess_games(username, time_class)
    except (HTTPError, httpx.HTTPStatusError, LichessRateLimitedError) as exc:
        if isinstance(exc, HTTPError):
            status = exc.code
        elif isinstance(exc, httpx.HTTPStatusError):
            status = exc.response.status_code
        else:
            status = 429
        if status in (404, 410):
            raise HTTPException(404, "사용자를 찾을 수 없습니다. 플랫폼과 사용자명을 확인하세요.") from exc
        if status == 429:
            raise HTTPException(429, "대국 조회 요청이 많습니다. 잠시 후 다시 검색하세요.") from exc
        raise HTTPException(502, f"공개 대국을 불러오지 못했습니다. (HTTP {status})") from exc
    except (TimeoutError, httpx.TimeoutException) as exc:
        raise HTTPException(504, "대국 조회 시간이 초과됐습니다. 다시 검색하세요.") from exc
    except (URLError, httpx.RequestError, json.JSONDecodeError, KeyError) as exc:
        raise HTTPException(502, "플랫폼의 공개 대국을 읽을 수 없습니다. 잠시 후 다시 검색하세요.") from exc
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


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
