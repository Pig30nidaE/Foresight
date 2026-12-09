"""Bounded paid-game coordinator. Ambiguous provider calls are never retried."""
import asyncio
import logging
import os
from contextlib import ExitStack, asynccontextmanager

import sqlalchemy as sa

from app.db.session import engine
from app.shared.services import opening_db
from . import store
from .play import play
from .review import Reviewer

logger = logging.getLogger(__name__)
# Session lock, deliberately held across commits and across the provider request.
_WORKER_LOCK = 0x464F52454152454E


async def _reviews(queue, emit):
    with ExitStack() as stack:
        reviewer = None
        unavailable = False
        while (job := await queue.get()) is not None:
            ply, board, move = job
            if reviewer is None and not unavailable:
                try:
                    reviewer = await asyncio.to_thread(stack.enter_context, Reviewer())
                except Exception:
                    logger.exception("Arena review engine unavailable")
                    unavailable = True
            if unavailable:
                await emit("review_error", ply, {"reason": "review_engine_unavailable"})
                continue
            try:
                steps = reviewer.evaluate(board, move)
            except Exception:
                logger.exception("Arena review failed for ply %s", ply)
                await emit("review_error", ply, {"reason": "review_failed"})
                continue
            while True:
                try:
                    data = await asyncio.to_thread(next, steps, None)
                except Exception:
                    logger.exception("Arena review failed for ply %s", ply)
                    await emit("review_error", ply, {"reason": "review_failed"})
                    break
                if data is None:
                    break
                await emit("review", ply, data)


async def execute(conn, key, game, ownership=None):
    write_lock = asyncio.Lock()

    @asynccontextmanager
    async def unguarded():
        yield

    async def emit(kind, ply, data):
        async with write_lock:
            # Never reconnect after an ambiguous match write.
            if conn.invalidated:
                raise RuntimeError("Arena match lost its database session")
            async with ownership() if ownership else unguarded():
                async with conn.begin():
                    await store.append(conn, key, kind, ply, data)

    queue = asyncio.Queue()  # at most max_calls entries, one engine per active match

    def on_move(ply, board, move):
        queue.put_nowait((ply, board, move))

    async with asyncio.TaskGroup() as group:
        group.create_task(_reviews(queue, emit))
        try:
            outcome = await play(game["white"], game["black"], game["start_fen"], game["moves"],
                                 game["max_calls"], emit, on_move,
                                 time_control=game.get("settings", {}).get("time_control"))
        finally:
            queue.put_nowait(None)
    await emit("finished", 0, outcome)


async def recover(conn):
    # Only the worker holding the global lock may do this. Never bill again for
    # a turn whose response may have been in flight when the old worker died.
    unfinished = (await conn.execute(sa.select(store.matches.c.id).where(store.matches.c.status == "running"))).scalars().all()
    for key in unfinished:
        await store.append(conn, key, "finished", 0, {"status": "interrupted", "result": "*", "reason": "worker_restart"})


async def claim(conn):
    row = (await conn.execute(sa.select(store.matches.c.id, store.matches.c.config)
            .where(store.matches.c.status == "queued").order_by(store.matches.c.created_at, store.matches.c.study_index,
                                                                 store.matches.c.id).limit(1))).one_or_none()
    if row:
        await conn.execute(store.matches.update().where(store.matches.c.id == row.id).values(status="running"))
    return row


def match_concurrency():
    value = int(os.getenv("ARENA_MATCH_CONCURRENCY", "1"))
    if value not in (1, 2):
        raise ValueError("ARENA_MATCH_CONCURRENCY must be 1 or 2")
    return value


class _Ownership:
    def __init__(self, conn):
        self.conn = conn
        self.lock = asyncio.Lock()
        self.lost = asyncio.Event()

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
        async with engine.connect() as conn:
            await execute(conn, row.id, row.config, ownership.guard)
    except Exception:
        # A failed or ambiguous match is never claimed again. Recovery marks
        # it interrupted on the next coordinator startup.
        logger.exception("Arena match %s stopped", row.id)


async def _coordinate(conn, concurrency):
    ownership = _Ownership(conn)
    active = set()
    try:
        while True:
            if ownership.lost.is_set():
                raise RuntimeError("Arena worker lost its database session")
            active = {task for task in active if not task.done()}
            row = None
            async with ownership.guard():
                if len(active) < concurrency:
                    row = await claim(conn)
            if row is not None:
                active.add(asyncio.create_task(_run_match(row, ownership)))
                continue
            # Also probes the lock session while provider calls are in flight.
            await asyncio.sleep(.5)
    finally:
        for task in active:
            task.cancel()
        await asyncio.gather(*active, return_exceptions=True)


async def main():
    if engine is None:
        raise RuntimeError("Set DATABASE_URL before starting the arena worker")
    concurrency = match_concurrency()
    async with engine.connect() as conn:
        try:
            async with conn.begin():
                if not await conn.scalar(sa.select(sa.func.pg_try_advisory_lock(_WORKER_LOCK))):
                    raise RuntimeError("Another arena worker is already running")
                await recover(conn)
            await opening_db.load_opening_db()
            await _coordinate(conn, concurrency)
        finally:
            # Close the physical session, not just the transaction/pooled handle.
            await conn.invalidate()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    asyncio.run(main())
