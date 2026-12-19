"""Free, authenticated game review with a quick preview and a refined result."""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import threading
import time
import zlib
from collections import OrderedDict
from contextlib import asynccontextmanager
from functools import partial
from typing import Any, AsyncIterator, Callable, Literal
from uuid import UUID

import anyio
from fastapi import APIRouter, Body, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy.exc import SQLAlchemyError
from starlette.responses import StreamingResponse

from app.api.deps import get_current_user
from app.core.config import settings
from app.features.profile.services.review_proof import verify_review_game
from app.features.profile.services.review_service import persist_review
from app.ml.game_analyzer import (
    DEFAULT_REVIEW_DEPTH,
    MAX_PGN_LENGTH,
    REVIEW_POLICY_VERSION,
    WDL_MODEL,
    BothPlayersAnalysisResult,
    PlayerAnalysisResult,
    analyze_game_streaming,
)
from app.ml.review_engine_pool import ReviewEnginePool
from app.models.schemas import Platform, StoredText

logger = logging.getLogger(__name__)
router = APIRouter()

_analysis_sem = asyncio.Semaphore(settings.STOCKFISH_CONCURRENT) if settings.STOCKFISH_CONCURRENT > 0 else None
_user_slot_map_lock = asyncio.Lock()
_user_analysis_locks: dict[str, asyncio.Lock] = {}
_user_analysis_refcounts: dict[str, int] = {}
_review_engines: ReviewEnginePool | None = None


def start_review_engines() -> None:
    global _review_engines
    stop_review_engines()
    if settings.STOCKFISH_REVIEW_IDLE_SECONDS:
        _review_engines = ReviewEnginePool(settings.STOCKFISH_REVIEW_IDLE_SECONDS)


def stop_review_engines() -> None:
    global _review_engines
    pool, _review_engines = _review_engines, None
    if pool is not None:
        pool.close()


@asynccontextmanager
async def _analysis_concurrency_slot() -> AsyncIterator[None]:
    if _analysis_sem is None:
        yield
    else:
        async with _analysis_sem:
            yield


@asynccontextmanager
async def _user_serial_slot(user_key: str) -> AsyncIterator[None]:
    async with _user_slot_map_lock:
        lock = _user_analysis_locks.get(user_key)
        if lock is None:
            lock = asyncio.Lock()
            _user_analysis_locks[user_key] = lock
        _user_analysis_refcounts[user_key] = _user_analysis_refcounts.get(user_key, 0) + 1

    try:
        async with lock:
            yield
    finally:
        with anyio.CancelScope(shield=True):
            async with _user_slot_map_lock:
                refs = _user_analysis_refcounts.get(user_key, 0) - 1
                if refs <= 0:
                    _user_analysis_refcounts.pop(user_key, None)
                    _user_analysis_locks.pop(user_key, None)
                else:
                    _user_analysis_refcounts[user_key] = refs


@asynccontextmanager
async def _analysis_execution_slot(user_key: str) -> AsyncIterator[None]:
    async with _user_serial_slot(user_key):
        async with _analysis_concurrency_slot():
            yield


def _resolve_requester_key(http_request: Request, current_user: Any) -> str:
    identity = (getattr(current_user, "id", None) or getattr(current_user, "public_id", None)
                or (getattr(current_user, "email", "") or "").strip().lower())
    if identity:
        return f"user:{hashlib.sha256(str(identity).encode()).hexdigest()[:16]}"
    ip = http_request.client.host if http_request.client else "unknown"
    return f"anon:{hashlib.sha256(ip.encode()).hexdigest()[:16]}"


# A cache entry contains only the final pass; preview results are never saved
# as complete or replayed as a different analysis depth.
_CACHE_MAXSIZE = 50
_CACHE_TTL_SEC = 3600
CacheKey = tuple[str, str, int, str, int, int, int, int]
_cache_lock = threading.Lock()
_analysis_stream_cache: OrderedDict[CacheKey, _StreamCacheEntry] = OrderedDict()


class _StreamCacheEntry:
    def __init__(self, payloads: list[str]) -> None:
        # JSON escapes literal newlines. Keep only the wire data, not the object
        # tree for every engine line or any requester-specific persistence state.
        self.compressed = zlib.compress("\n".join(payloads).encode(), level=1)
        self.ts = time.monotonic()

    def payloads(self) -> list[str]:
        return zlib.decompress(self.compressed).decode().split("\n")

    def fresh(self) -> bool:
        return time.monotonic() - self.ts < _CACHE_TTL_SEC


def _cache_key(game_id: str, pgn: str, depth: int) -> CacheKey:
    return (game_id, hashlib.sha256(pgn.encode()).hexdigest(), depth, REVIEW_POLICY_VERSION,
            settings.STOCKFISH_THREADS, settings.STOCKFISH_HASH_MB, settings.STOCKFISH_REVIEW_WORKERS,
            settings.STOCKFISH_REVIEW_MAX_NODES)


def _cache_get(key: CacheKey) -> _StreamCacheEntry | None:
    with _cache_lock:
        entry = _analysis_stream_cache.get(key)
        if entry is None:
            return None
        if not entry.fresh():
            del _analysis_stream_cache[key]
            return None
        _analysis_stream_cache.move_to_end(key)
        return entry


def _cache_set(key: CacheKey, entry: _StreamCacheEntry) -> None:
    with _cache_lock:
        _analysis_stream_cache[key] = entry
        _analysis_stream_cache.move_to_end(key)
        while len(_analysis_stream_cache) > _CACHE_MAXSIZE:
            _analysis_stream_cache.popitem(last=False)


class GameAnalysisRequest(BaseModel):
    pgn: StoredText = Field(min_length=1, max_length=MAX_PGN_LENGTH, pattern=r"\S")
    game_id: StoredText = Field(default="", max_length=120)
    stockfish_depth: Literal[12, 18, 24] = DEFAULT_REVIEW_DEPTH
    platform: Platform | None = None
    review_proof: StoredText | None = Field(default=None, max_length=4096)
    saved_game_id: UUID | None = None


def _summary_from_result(result: PlayerAnalysisResult) -> dict:
    return {
        "username": result.username, "color": result.color,
        "total_moves": result.total_moves, "accuracy": result.accuracy,
        "avg_cp_loss": result.avg_cp_loss, "tier_counts": result.tier_counts,
        "tier_percentages": result.tier_percentages, "unclassified_moves": result.unclassified_moves,
    }


def _result_event(kind: str, result: BothPlayersAnalysisResult) -> dict:
    return {
        "type": kind, "game_id": result.game_id, "depth": result.depth,
        "engine": result.engine, "wdl_model": WDL_MODEL, "policy_version": REVIEW_POLICY_VERSION,
        "nodes_budget": result.nodes_budget,
        "white": _summary_from_result(result.white_analysis),
        "black": _summary_from_result(result.black_analysis), "opening": result.opening,
    }


def _run_analysis(
    publish: Callable[[dict, str], None],
    request: GameAnalysisRequest,
    cache_key: CacheKey,
    cancel_event: threading.Event,
) -> None:
    final_payloads: list[str] = []
    phase = "preview"

    def emit(event: dict, *, keep: bool = False) -> None:
        payload = json.dumps(event, ensure_ascii=False)
        if keep:
            final_payloads.append(payload)
        if event["type"] == "complete":
            _cache_set(cache_key, _StreamCacheEntry(final_payloads))
        publish(event, payload)

    def on_init(data: dict) -> None:
        emit({"type": "init", **data}, keep=True)

    def on_phase(value: str, depth: int) -> None:
        nonlocal phase
        phase = value
        emit({"type": "phase", "phase": phase, "depth": depth}, keep=phase == "refining")

    def on_move(data: dict) -> None:
        emit({"type": "move", "data": data}, keep=phase == "refining")

    try:
        result = analyze_game_streaming(
            pgn_str=request.pgn, game_id=request.game_id, stockfish_depth=request.stockfish_depth,
            on_init=on_init, on_phase=on_phase, on_move=on_move,
            on_preview=lambda result: emit(_result_event("preview_complete", result)),
            cancel_event=cancel_event, engine_pool=_review_engines,
        )
        if result is None:
            return
        emit(_result_event("complete", result), keep=True)
    except ValueError as exc:
        emit({"type": "error", "message": str(exc)})
    except Exception:
        logger.exception("Game review failed")
        emit({"type": "error", "message": "Game review failed. Please retry."})


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


@router.post("/game/stream")
async def analyze_game_stream(
    http_request: Request,
    game_req: GameAnalysisRequest = Body(...),
    current_user=Depends(get_current_user),
):
    """Stream a free preview followed by refined analysis, with per-phase progress."""
    requester_key = _resolve_requester_key(http_request, current_user)
    ck = _cache_key(game_req.game_id, game_req.pgn, game_req.stockfish_depth)
    source = None
    if game_req.review_proof:
        source = verify_review_game(game_req.review_proof, game_req.platform, game_req.game_id, ck[1])
        if source is None:
            raise HTTPException(status_code=422, detail="Invalid game source. Refresh the records and retry.")

    # This sink is request-local: identical cached events may belong to two users
    # with different linked players. Never cache an award or a persistence error.
    final_moves: list[dict] | None = None

    async def render(event: dict | None, payload: str) -> str:
        nonlocal final_moves
        if source is not None:
            if event is None:
                event = json.loads(payload)
            if event["type"] == "phase" and event["phase"] == "refining":
                final_moves = []
            elif event["type"] == "move" and final_moves is not None:
                final_moves.append(event["data"])
            elif event["type"] == "complete" and final_moves is not None:
                try:
                    saved = await persist_review(
                        user=current_user, platform=game_req.platform, source=source,
                        proof=game_req.review_proof, pgn=game_req.pgn, final=event, moves=final_moves,
                        saved_game_id=game_req.saved_game_id,
                    )
                    if not saved:
                        return _sse({"type": "error", "message": "Saved game not found"})
                except SQLAlchemyError as exc:
                    # The database exception may contain private game data in SQL parameters.
                    logger.error("Could not save completed review (%s)", type(exc).__name__)
                    return _sse({"type": "error", "message": "Could not save the review. Please retry."})
        return f"data: {payload}\n\n"

    async def event_generator():
        yield _sse({"type": "queued"})
        cached = _cache_get(ck)
        if cached is not None:
            for payload in await asyncio.to_thread(cached.payloads):
                if await http_request.is_disconnected():
                    return
                yield await render(None, payload)
            return

        loop = asyncio.get_running_loop()
        events: asyncio.Queue[tuple[dict | None, str] | None] = asyncio.Queue()
        cancel_event = threading.Event()
        worker_started = False

        def publish(event: dict, payload: str) -> None:
            loop.call_soon_threadsafe(events.put_nowait, (event if source else None, payload))

        async def run():
            nonlocal worker_started
            try:
                async with _analysis_execution_slot(requester_key):
                    # A matching review may have finished while this request was queued.
                    cached_after_wait = _cache_get(ck)
                    if cached_after_wait is not None:
                        for payload in await asyncio.to_thread(cached_after_wait.payloads):
                            events.put_nowait((None, payload))
                        return
                    worker_started = True
                    await loop.run_in_executor(None, partial(_run_analysis, publish, game_req, ck, cancel_event))
            finally:
                events.put_nowait(None)

        task = asyncio.create_task(run())
        try:
            while True:
                if await http_request.is_disconnected():
                    break
                try:
                    event = await asyncio.wait_for(events.get(), timeout=0.5)
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
                    continue
                if event is None:
                    break
                yield await render(*event)
        finally:
            cancel_event.set()
            # Drop queued work immediately. An active search holds its execution
            # slot until the engine has completed the current move's bounded searches.
            if not worker_started and not task.done():
                task.cancel()
            with anyio.CancelScope(shield=True):
                try:
                    await asyncio.shield(task)
                except asyncio.CancelledError:
                    pass

    return StreamingResponse(
        event_generator(), media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "Connection": "keep-alive"},
    )
