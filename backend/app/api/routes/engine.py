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
from functools import partial

import anyio
import chess.engine
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from app.api.deps import get_current_user
from app.api.routes import game_analysis, studies
from app.core.limiter import limiter
from app.ml.position_analysis import analyse_position, position_board
from app.models.schemas import Platform
from app.shared.services.opening_search import search_openings
from app.shared.services.chessdotcom import ChessDotComService
from app.shared.services.lichess import LichessRateLimitedError, LichessService
from app.ml.move_classifier import analyze_games_sync

logger = logging.getLogger(__name__)

router = APIRouter()
router.include_router(studies.router)
chessdotcom_svc = ChessDotComService()
lichess_svc = LichessService()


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

    cancel = threading.Event()
    started = False
    requester = game_analysis._resolve_requester_key(request, me)

    async def run():
        nonlocal started
        async with game_analysis._analysis_execution_slot(requester):
            started = True
            return await asyncio.to_thread(analyse_position, board, cancel, game_analysis._review_engines)

    task = asyncio.create_task(run())
    try:
        # Stop abandoned work while queued as well as during a UCI search.
        loop = asyncio.get_running_loop()
        deadline = loop.time() + 8
        while loop.time() < deadline:
            done, _pending = await asyncio.wait((task,), timeout=0.08)
            if done:
                return task.result()
            if await request.is_disconnected():
                raise HTTPException(499, "Client disconnected")
        raise HTTPException(503, "Engine busy", headers={"Retry-After": "2"})
    except (OSError, chess.engine.EngineError, TimeoutError) as exc:
        logger.exception("Position analysis failed")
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
    **섹션 3-B: 수 품질 분석**

    - **Best** ≤5% 승률 손실 ✅
    - **Excellent** 5~10% 👍
    - **Good** 10~20% 🆗
    - **Inaccuracy** 20~40% ⚡
    - **Mistake** 40~70% ❌
    - **Blunder** >70% 💀

    `accuracy`: Chess.com 방식 정확도 (0~100)
    `acpl`: 평균 센티폰 손실 (낮을수록 좋음)
    """
    try:
        # ── 게임 목록 가져오기 ──────────────────────────────
        fetch_limit = max_games * 6   # time_class 필터 후 확보하기 위해 여유분
        if platform == Platform.chessdotcom:
            games = await chessdotcom_svc.get_recent_games(username, fetch_limit)
        else:
            games = await lichess_svc.get_recent_games(username, fetch_limit, time_class, evals=False)

        # time_class 필터 + PGN 있는 게임만
        filtered = [g for g in games if g.time_class == time_class and g.pgn]

        if not filtered:
            raise HTTPException(
                status_code=404,
                detail=f"'{time_class}' 타임클래스 게임 중 PGN이 있는 게임을 찾을 수 없습니다.",
            )

        logger.info(
            f"[{username}] {time_class} 게임 {len(filtered)}개 확보 → "
            f"최대 {max_games}게임 분석 시작 (수당 {time_per_move}s)"
        )

        # ── Stockfish 분석 (스레드 풀에서 동기 실행) ────────
        loop = asyncio.get_event_loop()
        fn = partial(
            analyze_games_sync,
            games=filtered,
            username=username,
            max_games=max_games,
            time_per_move=time_per_move,
            platform=platform.value,
            time_class=time_class,
        )
        stats = await loop.run_in_executor(None, fn)

        # ── 응답 직렬화 ─────────────────────────────────────
        return {
            "username": stats.username,
            "platform": stats.platform,
            "time_class": stats.time_class,
            "games_analyzed": stats.games_analyzed,
            "total_moves": stats.total_moves,
            "accuracy": stats.accuracy,
            "acpl": stats.acpl,
            "categories": [
                {
                    "category": c.category,
                    "emoji": c.emoji,
                    "color": c.color,
                    "count": c.count,
                    "percentage": c.percentage,
                }
                for c in stats.categories
            ],
        }

    except HTTPException:
        raise
    except LichessRateLimitedError:
        raise
    except Exception as exc:
        logger.exception("Move quality analysis failed")
        raise HTTPException(status_code=500, detail="Move quality analysis failed") from exc
