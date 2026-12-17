"""Bounded paid-game coordinator. Ambiguous provider calls are never retried."""
import asyncio
import logging
import os
from contextlib import ExitStack, asynccontextmanager

import chess
import sqlalchemy as sa

from app.db.session import engine
from app.shared.services import opening_db
from . import league_runner, providers, recovery, store
from .play import DEFAULT_VARIANT, PROMPT_VERSION, play
from .review import Reviewer

logger = logging.getLogger(__name__)
# Session lock, deliberately held across commits and across the provider request.
_WORKER_LOCK = 0x464F52454152454E
MAX_MATCH_CONCURRENCY = 30
MAX_RESTARTS_PER_MOVE = 3
# Stockfish engines each own a hash table. Limit analysis separately from
# network concurrency, and lend an engine for one move, not an entire game.
_REVIEW_SLOTS = 4


class _MatchStopped(Exception):
    pass


async def _engine_call(fn, *args):
    # Never lend an engine to another board before the UCI operation stops.
    task = asyncio.create_task(asyncio.to_thread(fn, *args))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        await task
        raise


class _ReviewPool:
    def __init__(self):
        self.capacity = asyncio.Semaphore(_REVIEW_SLOTS)
        self.idle = []

    @asynccontextmanager
    async def acquire(self):
        async with self.capacity:
            if self.idle:
                reviewer, stack = self.idle.pop()
            else:
                stack = ExitStack()
                try:
                    reviewer = await _engine_call(stack.enter_context, Reviewer())
                except asyncio.CancelledError:
                    await _engine_call(stack.close)
                    raise
                except Exception:
                    logger.exception("Arena review engine unavailable")
                    yield None
                    return
            try:
                yield reviewer
            finally:
                self.idle.append((reviewer, stack))

    async def close(self):
        while self.idle:
            _, stack = self.idle.pop()
            await _engine_call(stack.close)


async def _reviews(queue, emit, pool):
    unavailable = False
    while (job := await queue.get()) is not None:
        ply, board, move = job
        if unavailable:
            await emit("review_error", ply, {"reason": "review_engine_unavailable"})
            continue
        async with pool.acquire() as reviewer:
            if reviewer is None:
                unavailable = True
                await emit("review_error", ply, {"reason": "review_engine_unavailable"})
                continue
            steps = reviewer.evaluate(board, move)
            while True:
                try:
                    data = await _engine_call(next, steps, None)
                except Exception:
                    logger.exception("Arena review failed for ply %s", ply)
                    await emit("review_error", ply, {"reason": "review_failed"})
                    break
                if data is None:
                    break
                await emit("review", ply, data)


async def execute(conn, key, game, ownership=None, *, mode=None):
    write_lock = asyncio.Lock()

    async def emit(kind, ply, data):
        async with write_lock:
            # The ownership guard already serializes writes on its session.
            # Don't reserve one PostgreSQL connection per waiting model call.
            if conn.invalidated:
                raise RuntimeError("Arena match lost its database session")
            async with ownership.guard() if ownership else conn.begin():
                appended = await store.append(conn, key, kind, ply, data)
            if not appended:
                raise _MatchStopped()

    settings = game.get("settings", {})
    # A queued batch from an older deployment must not become a paid single game.
    if ((mode is not None and mode not in store.PLAYED_MODES)
            or settings.get("prompt_version", PROMPT_VERSION) != PROMPT_VERSION):
        await emit("finished", 0, {"status": "interrupted", "result": "*", "reason": "policy_changed"})
        return
    async with ownership.guard() if ownership else conn.begin():
        resumed = await recovery.load(conn, key)
    queue = asyncio.Queue()
    last_ply = len(resumed["moves"]) if resumed else 0
    if resumed:  # the review engine may have stopped before the last moves
        board = chess.Board(game["start_fen"]) if game["start_fen"] else chess.Board()
        for uci in game["moves"]:
            board.push_uci(uci)
        for ply, uci in enumerate(resumed["moves"], 1):
            move = chess.Move.from_uci(uci)
            if ply not in resumed["reviewed"]:
                queue.put_nowait((ply, board.copy(stack=True), move))
            board.push(move)

    def on_move(ply, board, move):
        nonlocal last_ply
        last_ply = ply
        queue.put_nowait((ply, board, move))

    pool = ownership.reviews if ownership else _ReviewPool()
    try:
        async with asyncio.TaskGroup() as group:
            group.create_task(_reviews(queue, emit, pool))
            try:
                outcome = await play(game["white"], game["black"], game["start_fen"], game["moves"],
                                     game["max_calls"], emit, on_move,
                                     time_control=settings.get("time_control"), model_settings=game.get("model_settings"),
                                     position_only=settings.get("position_only", False),
                                     auto_opening="line" in (game.get("opening_draw") or {}),
                                     prompt_variant=settings.get("prompt_variant", DEFAULT_VARIANT), resume=resumed)
            finally:
                queue.put_nowait(None)
    finally:
        if not ownership:
            await pool.close()
    await emit("finished", last_ply if outcome.get("reason") == "resignation" else 0, outcome)


async def recover(conn):
    """Put the games of a stopped worker back in the queue. Only the global lock holder may do this.

    The request in flight is lost and billed again. A game that keeps stopping the
    worker on the same move is given up, so it cannot do that forever.
    """
    rows = (await conn.execute(sa.select(store.matches.c.id, store.matches.c.config)
                               .where(store.matches.c.status == "running"))).all()
    for key, config in rows:
        reason = "worker_restart"
        if config.get("settings", {}).get("prompt_version", PROMPT_VERSION) != PROMPT_VERSION:
            reason = "policy_changed"
        try:
            state = await recovery.load(conn, key)
        except recovery.CannotResume:
            logger.exception("Arena match %s cannot be continued", key)
        else:
            if reason == "worker_restart" and (state is None or state["restarts"] < MAX_RESTARTS_PER_MOVE):
                if state is not None:
                    await store.append(conn, key, "resumed", 0, {"reason": reason, **(
                        {"clock_ms": state["clock_ms"]} if state["clock_ms"] else {})})
                await conn.execute(store.matches.update().where(store.matches.c.id == key).values(status="queued"))
                continue
        await store.append(conn, key, "finished", 0, {"status": "interrupted", "result": "*", "reason": reason})


def model_limits():
    """Simultaneous games per model, e.g. ARENA_MODEL_MATCH_LIMITS=vertex-grok-4.7=2,other=1."""
    limits = {}
    for item in filter(None, (part.strip() for part in os.getenv("ARENA_MODEL_MATCH_LIMITS", "").split(","))):
        model, _, count = item.rpartition("=")
        if not model or not count.isdecimal() or int(count) < 1:
            raise ValueError("ARENA_MODEL_MATCH_LIMITS must look like model=2,other=1")
        limits[model] = int(count)
    return limits


async def claim(conn):
    m = store.matches
    white, black = (m.c.config[side].astext for side in ("white", "black"))
    ready = [m.c.status == "queued"]
    for model, limit in model_limits().items():
        plays = sa.or_(white == model, black == model)
        running = await conn.scalar(sa.select(sa.func.count()).where(m.c.status == "running", plays))
        if running >= limit:
            ready.append(sa.not_(plays))
    query = (sa.select(m.c.id, m.c.config, m.c.mode).where(*ready)
             .order_by(m.c.created_at, m.c.study_index, m.c.id)
             .limit(1).with_for_update(skip_locked=True))
    row = (await conn.execute(query)).one_or_none()
    if row:
        await conn.execute(store.matches.update().where(store.matches.c.id == row.id).values(status="running"))
    return row


def match_concurrency():
    value = int(os.getenv("ARENA_MATCH_CONCURRENCY", "3"))
    if not 1 <= value <= MAX_MATCH_CONCURRENCY:
        raise ValueError(f"ARENA_MATCH_CONCURRENCY must be between 1 and {MAX_MATCH_CONCURRENCY}")
    return value


class _Ownership:
    def __init__(self, conn):
        self.conn = conn
        self.lock = asyncio.Lock()
        self.lost = asyncio.Event()
        self.reviews = _ReviewPool()

    @asynccontextmanager
    async def guard(self):
        async with self.lock:
            if self.lost.is_set() or self.conn.invalidated:
                self.lost.set()
                raise RuntimeError("Arena worker lost its database session")
            try:
                async with self.conn.begin():
                    # A successful round trip on the original session fences
                    # every claim and every event preceding a provider call.
                    try:
                        await self.conn.execute(sa.select(1))
                    except BaseException:
                        self.lost.set()
                        raise
                    yield
            except BaseException:
                # Any failed guarded transaction makes ownership uncertain.
                self.lost.set()
                raise


async def _run_match(row, ownership):
    try:
        try:
            await execute(ownership.conn, row.id, row.config, ownership, mode=row.mode)
        except* _MatchStopped:
            pass
    except Exception:
        # A failed or ambiguous match is not claimed again by this worker.
        # Recovery continues it on the next coordinator startup.
        logger.exception("Arena match %s stopped", row.id)


async def _coordinate(conn, concurrency):
    ownership = _Ownership(conn)
    active = {}
    try:
        while True:
            if ownership.lost.is_set():
                raise RuntimeError("Arena worker lost its database session")
            active = {task: key for task, key in active.items() if not task.done()}
            row = None
            stopped = set()
            async with ownership.guard():
                if active:
                    running = set((await conn.execute(
                        sa.select(store.matches.c.id).where(
                            store.matches.c.id.in_(active.values()), store.matches.c.status == "running"
                        )
                    )).scalars())
                    stopped = {task for task, key in active.items() if key not in running}
                if len(active) - len(stopped) < concurrency:
                    row = await claim(conn)
            for task in stopped:
                task.cancel()
                del active[task]
            if stopped:
                await asyncio.gather(*stopped, return_exceptions=True)
            if row is not None:
                active[asyncio.create_task(_run_match(row, ownership))] = row.id
                continue
            if not active:
                await ownership.reviews.close()
            # Also probes the lock session while provider calls are in flight.
            await asyncio.sleep(.5)
    finally:
        for task in active:
            task.cancel()
        await asyncio.gather(*active, return_exceptions=True)
        await ownership.reviews.close()


async def main():
    if engine is None:
        raise RuntimeError("Set DATABASE_URL before starting the arena worker")
    concurrency = match_concurrency()
    model_limits()  # reject a bad setting before taking the lock
    async with engine.connect() as conn:
        try:
            async with conn.begin():
                if not await conn.scalar(sa.select(sa.func.pg_try_advisory_lock(_WORKER_LOCK))):
                    raise RuntimeError("Another arena worker is already running")
                await recover(conn)
            await opening_db.load_opening_db()
            async with providers.worker_session():
                leagues = asyncio.create_task(league_runner.run())
                try:
                    await _coordinate(conn, concurrency)
                finally:
                    leagues.cancel()
                    await asyncio.gather(leagues, return_exceptions=True)
        finally:
            # Close the physical session, not just the transaction/pooled handle.
            await conn.invalidate()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
