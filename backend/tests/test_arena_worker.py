"""Worker integration tests require an explicitly disposable PostgreSQL database."""
import asyncio
import os
from uuid import uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import create_async_engine

from app.features.arena import providers, store, worker


@pytest.mark.parametrize("configured,expected", [(None, 1), ("1", 1), ("2", 2)])
def test_match_concurrency_config(monkeypatch, configured, expected):
    if configured is None:
        monkeypatch.delenv("ARENA_MATCH_CONCURRENCY", raising=False)
    else:
        monkeypatch.setenv("ARENA_MATCH_CONCURRENCY", configured)
    assert worker.match_concurrency() == expected


@pytest.mark.parametrize("configured", ["0", "3", "invalid"])
def test_match_concurrency_rejects_invalid_values(monkeypatch, configured):
    monkeypatch.setenv("ARENA_MATCH_CONCURRENCY", configured)
    with pytest.raises(ValueError):
        worker.match_concurrency()


@pytest.mark.skipif(not os.getenv("ARENA_TEST_DATABASE_URL"), reason="requires a disposable PostgreSQL database")
@pytest.mark.parametrize("concurrency", [1, 2])
def test_coordinator_bounds_calls_and_recovers_without_replay(monkeypatch, concurrency):
    async def scenario():
        url = os.environ["ARENA_TEST_DATABASE_URL"]
        schema = "arena_test_" + uuid4().hex
        admin = create_async_engine(url)
        db = create_async_engine(url, connect_args={"server_settings": {"search_path": schema}})
        monkeypatch.setattr(worker, "engine", db)
        monkeypatch.setenv("ARENA_MATCH_CONCURRENCY", str(concurrency))
        started = asyncio.Queue()
        releases = [asyncio.Event(), asyncio.Event()]
        calls = []

        async def fake_request(model, prompt, summary, *, max_output_tokens):
            index = len(calls)
            calls.append(model)
            started.put_nowait(index)
            await releases[index].wait()
            raise providers.ProviderInterrupted("provider_stream_interrupted")

        async def load_openings():
            pass

        monkeypatch.setattr(providers, "request_move", fake_request)
        monkeypatch.setattr(worker.opening_db, "load_opening_db", load_openings)
        config = {"white": "gpt-6.1-terra", "black": "gpt-6-luna", "start_fen": None, "moves": [], "max_calls": 1}
        task = None
        try:
            async with admin.begin() as conn:
                await conn.execute(sa.schema.CreateSchema(schema))
            async with db.begin() as conn:
                for table in (store.matches, store.events):
                    await conn.run_sync(table.create)
                old = await store.enqueue(conn, [config])
                await conn.execute(store.matches.update().where(store.matches.c.id == old).values(status="running"))
                await store.append(conn, old, "turn", 1, {"model": "old"})
                first = await store.enqueue(conn, [config])
                second = await store.enqueue(conn, [config])
            task = asyncio.create_task(worker.main())
            assert await asyncio.wait_for(started.get(), 5) == 0
            async with db.connect() as conn:
                _, recovered = await store.snapshots(conn, old)
                assert recovered[0]["status"] == "interrupted"
                assert recovered[0]["events"][-1]["data"]["reason"] == "worker_restart"
            if concurrency == 2:
                assert await asyncio.wait_for(started.get(), 5) == 1
            else:
                with pytest.raises(asyncio.TimeoutError):
                    await asyncio.wait_for(started.get(), 0.8)
                releases[0].set()
                assert await asyncio.wait_for(started.get(), 5) == 1
            releases[0].set()
            releases[1].set()
            async def finished():
                while True:
                    async with db.connect() as conn:
                        statuses = (await conn.execute(sa.select(store.matches.c.status).where(store.matches.c.id.in_([first, second])))).scalars().all()
                    if statuses == ["interrupted", "interrupted"]:
                        return
                    await asyncio.sleep(.05)
            await asyncio.wait_for(finished(), 5)
            assert len(calls) == 2
            async with db.connect() as conn:
                for key in (first, second):
                    _, games = await store.snapshots(conn, key)
                    events = games[0]["events"]
                    assert [e["type"] for e in events] == ["turn", "attempt", "finished"]
                    assert events[1]["data"]["error"] == "provider_stream_interrupted"
                    assert events[2]["data"]["result"] == "*" and events[2]["data"]["status"] == "interrupted"
        finally:
            if task is not None:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            await db.dispose()
            async with admin.begin() as conn:
                await conn.execute(sa.schema.DropSchema(schema, cascade=True, if_exists=True))
            await admin.dispose()

    asyncio.run(scenario())


@pytest.mark.skipif(not os.getenv("ARENA_TEST_DATABASE_URL"), reason="requires a disposable PostgreSQL database")
def test_lost_lock_session_cancels_both_calls_and_recovery_does_not_replay(monkeypatch):
    async def scenario():
        schema = "arena_test_" + uuid4().hex
        admin = create_async_engine(os.environ["ARENA_TEST_DATABASE_URL"])
        db = create_async_engine(os.environ["ARENA_TEST_DATABASE_URL"], connect_args={"server_settings": {"search_path": schema}})
        monkeypatch.setattr(worker, "engine", db)
        monkeypatch.setenv("ARENA_MATCH_CONCURRENCY", "2")
        owners = []
        original = worker._Ownership

        class CaptureOwnership(original):
            def __init__(self, conn):
                super().__init__(conn)
                owners.append(self)

        started = asyncio.Queue()
        cancelled = []

        async def fake_request(model, prompt, summary, *, max_output_tokens):
            started.put_nowait(model)
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.append(model)

        async def load_openings():
            pass

        monkeypatch.setattr(worker, "_Ownership", CaptureOwnership)
        monkeypatch.setattr(worker.opening_db, "load_opening_db", load_openings)
        monkeypatch.setattr(providers, "request_move", fake_request)
        config = {"white": "gpt-6.1-terra", "black": "gpt-6-luna", "start_fen": None, "moves": [], "max_calls": 1}
        task = None
        try:
            async with admin.begin() as conn:
                await conn.execute(sa.schema.CreateSchema(schema))
            async with db.begin() as conn:
                for table in (store.matches, store.events):
                    await conn.run_sync(table.create)
                keys = [await store.enqueue(conn, [config]) for _ in range(2)]
            task = asyncio.create_task(worker.main())
            await asyncio.wait_for(started.get(), 5)
            await asyncio.wait_for(started.get(), 5)
            async with owners[0].lock:
                await owners[0].conn.invalidate()
            with pytest.raises(RuntimeError, match="lost its database session"):
                await asyncio.wait_for(task, 5)
            assert len(cancelled) == 2
            async with db.begin() as conn:
                assert await conn.scalar(sa.select(sa.func.pg_try_advisory_lock(worker._WORKER_LOCK)))
                try:
                    await worker.recover(conn)
                finally:
                    await conn.execute(sa.select(sa.func.pg_advisory_unlock(worker._WORKER_LOCK)))
            async with db.connect() as conn:
                for key in keys:
                    _, games = await store.snapshots(conn, key)
                    assert games[0]["status"] == "interrupted"
                    assert [e["type"] for e in games[0]["events"]] == ["turn", "finished"]
                    assert games[0]["events"][-1]["data"]["reason"] == "worker_restart"
            assert started.empty()
        finally:
            if task is not None and not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            await db.dispose()
            async with admin.begin() as conn:
                await conn.execute(sa.schema.DropSchema(schema, cascade=True, if_exists=True))
            await admin.dispose()

    asyncio.run(scenario())


def test_reviews_do_not_block_next_turn_and_historical_adjudication_is_ignored(monkeypatch):
    async def scenario():
        emitted = []
        release = asyncio.Event()
        reviewed = asyncio.Event()

        class Connection:
            invalidated = False

            def begin(self):
                return self

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                pass

        async def reviews(queue, emit):
            assert await queue.get() == (1, "before", "move")
            reviewed.set()
            await release.wait()
            assert await queue.get() is None

        async def append(conn, key, kind, ply, data):
            emitted.append((kind, data))

        async def play(white, black, start_fen, moves, max_calls, emit, on_move, *, time_control):
            assert time_control == {"initial_ms": 900000, "increment_ms": 0}
            on_move(1, "before", "move")
            await reviewed.wait()
            release.set()
            return {"status": "limit", "result": "*", "reason": "call_limit"}

        monkeypatch.setattr(worker, "_reviews", reviews)
        monkeypatch.setattr(worker, "play", play)
        monkeypatch.setattr(store, "append", append)
        game = {"white": "a", "black": "b", "start_fen": None, "moves": [], "max_calls": 2,
                "settings": {"adjudication": {"enabled": True},
                             "time_control": {"initial_ms": 900000, "increment_ms": 0}}}
        await worker.execute(Connection(), uuid4(), game)
        assert emitted == [("finished", {"status": "limit", "result": "*", "reason": "call_limit"})]

    asyncio.run(scenario())
