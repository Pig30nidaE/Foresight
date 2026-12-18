"""
엔진 분석 엔드포인트
────────────────────────────────────────────────────
Stockfish 기반 수 품질 분석 (섹션 3-B)

GET /engine/move-quality/{platform}/{username}
  → 최근 N게임을 Stockfish로 분석하여
    Best / Excellent / Good / Inaccuracy / Mistake / Blunder 비율과
    정확도(Chess.com 방식) 반환

주의: Stockfish를 수별로 call하므로 분석 시간은
      games × moves × time_per_move 에 비례한다.
      (기본값: 5게임 × 약 35수 × 0.1초 ≈ 18초)
"""
import asyncio
import logging
import threading
from collections.abc import Callable
from typing import TypeVar

import anyio
import chess.engine
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.api.deps import get_current_user
from app.api.routes import game_analysis, studies
from app.api.routes.games import load_games
from app.core.limiter import limiter
from app.ml.position_analysis import analyse_position, position_board
from app.models.schemas import Platform
from app.shared.services.opening_search import search_openings
from app.ml.move_classifier import analyze_games_sync

logger = logging.getLogger(__name__)

router = APIRouter()
router.include_router(studies.router)
_Result = TypeVar("_Result")


@router.get("/openings")
@limiter.limit("120/minute")
def opening_search(request: Request, q: str = Query("", max_length=200),
                   offset: int = Query(0, ge=0, le=100000), limit: int = Query(40, ge=1, le=100)):
    try:
        return search_openings(q, offset, limit)
    except (OSError, ValueError) as exc:
        logger.exception("Local opening book unavailable")
        raise HTTPException(503, "Opening book unavailable") from exc


class PositionRequest(BaseModel):
    fen: str = Field(min_length=15, max_length=120)


@router.post("/position")
@limiter.limit("90/minute")
async def position_analysis(request: Request, payload: PositionRequest, me=Depends(get_current_user)):
    """Share the review process pool and user/global capacity, never a running search."""
    try:
        board = position_board(payload.fen)
    except ValueError as exc:
        raise HTTPException(422, "Invalid FEN") from exc

    return await _run_search(
        request, me, lambda cancel: analyse_position(board, cancel, game_analysis._review_engines), timeout=8,
    )


async def _run_search(
    request: Request, me, search: Callable[[threading.Event], _Result], *, timeout: float | None = None,
) -> _Result:
    """Release queued work immediately, but hold capacity until an active UCI search stops."""
    requester = game_analysis._resolve_requester_key(request, me)
    cancel = threading.Event()
    started = False

    async def run():
        nonlocal started
        async with game_analysis._analysis_execution_slot(requester):
            started = True
            return await asyncio.to_thread(search, cancel)

    task = asyncio.create_task(run())
    try:
        # Stop abandoned work while queued as well as during a UCI search.
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout if timeout is not None else None
        while deadline is None or loop.time() < deadline:
            done, _pending = await asyncio.wait((task,), timeout=0.08 if deadline else 0.25)
            if done:
                return task.result()
            if await request.is_disconnected():
                raise HTTPException(499, "Client disconnected")
        raise HTTPException(503, "Engine busy", headers={"Retry-After": "2"})
    except (OSError, chess.engine.EngineError, TimeoutError) as exc:
        logger.exception("Stockfish search failed")
        raise HTTPException(503, "Engine unavailable") from exc
    finally:
        cancel.set()
        if not task.done():
            if not started:
                task.cancel()
            with anyio.CancelScope(shield=True):
                await asyncio.shield(asyncio.gather(task, return_exceptions=True))


@router.get("/move-quality/{platform}/{username}")
async def get_move_quality(
    request: Request,
    platform: Platform,
    username: str,
    time_class: str = Query(default="bullet", description="bullet | blitz | rapid"),
    max_games: int = Query(default=5, ge=1, le=15, description="분석할 최대 게임 수 (1~15)"),
    time_per_move: float = Query(
        default=0.1, ge=0.05, le=0.5,
        description="Stockfish 수당 분석 시간(초). 높을수록 정확, 느려짐",
    ),
):
    """
    승률 손실에 따라 각 수를 분류합니다. `accuracy`는 정확도(0~100),
    `acpl`은 평균 센티폰 손실입니다.
    """
    games = await load_games(platform, username, time_class, max_games * 6, None, None)
    if not any(game.pgn and game.time_class == time_class for game in games):
        raise HTTPException(404, f"'{time_class}' 타임클래스 게임 중 PGN이 있는 게임을 찾을 수 없습니다.")

    def search(cancel: threading.Event):
        return analyze_games_sync(
            games=games, username=username, max_games=max_games, time_per_move=time_per_move,
            platform=platform.value, time_class=time_class, cancel=cancel,
        )

    return await _run_search(request, None, search)
