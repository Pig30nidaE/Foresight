"""Worker integration tests require an explicitly disposable PostgreSQL database."""
import asyncio
import os
from uuid import uuid4

import httpx
import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import create_async_engine

from app.features.arena import play, providers, recovery, store, worker
from app.features.arena.provider_adapters import session


@pytest.mark.parametrize("configured,expected", [(None, 3), ("1", 1), ("2", 2), ("3", 3), ("6", 6), ("15", 15), ("30", 30)])
def test_match_concurrency_config(monkeypatch, configured, expected):
    if configured is None:
        monkeypatch.delenv("ARENA_MATCH_CONCURRENCY", raising=False)
    else:
        monkeypatch.setenv("ARENA_MATCH_CONCURRENCY", configured)
    assert worker.match_concurrency() == expected


@pytest.mark.parametrize("configured", ["0", "31", "invalid"])
def test_match_concurrency_rejects_invalid_values(monkeypatch, configured):
    monkeypatch.setenv("ARENA_MATCH_CONCURRENCY", configured)
    with pytest.raises(ValueError):
        worker.match_concurrency()


@pytest.mark.skipif(not os.getenv("ARENA_TEST_DATABASE_URL"), reason="requires a disposable PostgreSQL database")
@pytest.mark.parametrize("concurrency", [1, 2, 3, 6, 15, 30])
def test_coordinator_bounds_calls_and_recovers_without_replay(monkeypatch, concurrency):
    async def scenario():
        url = os.environ["ARENA_TEST_DATABASE_URL"]
        schema = "arena_test_" + uuid4().hex
        admin = create_async_engine(url)
        db = create_async_engine(url, connect_args={"server_settings": {"search_path": schema}})
        monkeypatch.setattr(worker, "engine", db)
        monkeypatch.setenv("ARENA_MATCH_CONCURRENCY", str(concurrency))
        started = asyncio.Queue()
        releases = [asyncio.Event() for _ in range(concurrency + 1)]
        calls = []

        async def fake_request(model, prompt, summary, *, total_timeout):
            index = len(calls)
            calls.append(model)
            started.put_nowait(index)
            await releases[index].wait()
            raise providers.ProviderInterrupted("provider_stream_interrupted")

        async def load_openings():
            pass

        monkeypatch.setattr(play, "CONNECTION_RETRIES", 0)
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
                for _ in range(worker.MAX_RESTARTS_PER_MOVE):  # this game keeps stopping the worker
                    await store.append(conn, old, "resumed", 0, {"reason": "worker_restart"})
                keys = [await store.enqueue(conn, [config]) for _ in releases]
            task = asyncio.create_task(worker.main())
            assert await asyncio.wait_for(started.get(), 5) == 0
            async with db.connect() as conn:
                _, recovered = await store.snapshots(conn, old)
                assert recovered[0]["status"] == "interrupted"
                assert recovered[0]["events"][-1]["data"]["reason"] == "worker_restart"
            for index in range(1, concurrency):
                assert await asyncio.wait_for(started.get(), 5) == index
            async with db.connect() as conn:
                active = await store.list_matches(conn, limit=concurrency + 1, offset=0, active=True)
                assert [row["status"] for row in active["matches"]] == ["running"] * concurrency + ["queued"]
            assert started.empty()
            releases[0].set()
            assert await asyncio.wait_for(started.get(), 5) == concurrency
            for release in releases[1:]:
                release.set()
            async def finished():
                while True:
                    async with db.connect() as conn:
                        statuses = (await conn.execute(sa.select(store.matches.c.status).where(store.matches.c.id.in_(keys)))).scalars().all()
                    if statuses == ["interrupted"] * len(keys):
                        return
                    await asyncio.sleep(.05)
            await asyncio.wait_for(finished(), 5)
            assert len(calls) == len(keys)
            async with db.connect() as conn:
                for key in keys:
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

        async def fake_request(model, prompt, summary, *, total_timeout):
            started.put_nowait(model)
            try:
                await asyncio.Event().wait()
            finally:
                cancelled.append(model)

        async def load_openings():
            pass

        monkeypatch.setattr(worker, "_Ownership", CaptureOwnership)
        monkeypatch.setattr(worker.opening_db, "load_opening_db", load_openings)
        monkeypatch.setattr(play, "CONNECTION_RETRIES", 0)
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
                    assert games[0]["status"] == "queued"
                    assert [e["type"] for e in games[0]["events"]] == ["turn", "resumed"]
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


def test_same_provider_streams_overlap_after_headers_and_honor_cooldown():
    async def scenario():
        config = {"provider": "hosted"}
        released_headers = asyncio.Event()
        finish = asyncio.Event()

        async def stream():
            await providers.wait_for_capacity(config, 10)
            session.observe_response(httpx.Response(200))
            released_headers.set()
            await finish.wait()
            providers.release_capacity()

        async with providers.worker_session():
            first = asyncio.create_task(stream())
            await released_headers.wait()
            async with asyncio.timeout(2):
                await providers.wait_for_capacity(config, 10)
                assert not first.done()
                session.observe_response(httpx.Response(429, headers={"retry-after-ms": "45000"}))
                with pytest.raises(providers.ProviderInterrupted, match="provider_rate_limit"):
                    await providers.wait_for_capacity(config, 10)
            finish.set()
            await first

    asyncio.run(scenario())


def test_cancelled_turn_write_does_not_block_next_game():
    async def scenario():
        config = {"provider": "hosted", "api_model_id": "m"}
        writing = asyncio.Event()

        async def emit(kind, ply, data):
            writing.set()
            await asyncio.Event().wait()

        async with providers.worker_session():
            task = asyncio.create_task(worker.play("a", "b", None, [], 1, emit, lambda *_: None,
                                                   model_settings={"white": config}))
            await writing.wait()
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
            async with asyncio.timeout(2):
                await providers.wait_for_capacity(config, 10)
                providers.release_capacity()

    asyncio.run(scenario())


def test_review_pool_lends_engines_per_move_and_isolates_failed_analysis(monkeypatch):
    async def scenario():
        closed, events = [], []
        class Reviewer:
            def __enter__(self):
                return self

            def __exit__(self, *exc):
                closed.append(self)

            def evaluate(self, board, move):
                if move == "bad":
                    raise ValueError("invalid")
                yield {"move": move, "stage": "preview"}
                yield {"move": move, "stage": "final"}

        async def emit(kind, ply, data):
            events.append((kind, ply, data.get("move"), data.get("stage")))

        monkeypatch.setattr(worker, "Reviewer", Reviewer)
        monkeypatch.setattr(worker, "_REVIEW_SLOTS", 1)
        pool = worker._ReviewPool()
        async def analyze(ply, move):
            queue = asyncio.Queue()
            queue.put_nowait((ply, None, move))
            queue.put_nowait(None)
            await worker._reviews(queue, emit, pool)

        await asyncio.gather(analyze(1, "bad"), analyze(2, "e2e4"), analyze(3, "d2d4"))
        await pool.close()
        assert len(closed) == 1
        assert events == [("review_error", 1, None, None),
                          ("review", 2, "e2e4", "preview"), ("review", 2, "e2e4", "final"),
                          ("review", 3, "d2d4", "preview"), ("review", 3, "d2d4", "final")]

    asyncio.run(scenario())


def test_worker_records_resignation_after_actual_moves(monkeypatch):
    async def no_progress(*_):
        return None
    monkeypatch.setattr(recovery, "load", no_progress)
    async def scenario():
        events = []

        class Connection:
            invalidated = False

            def begin(self):
                return self

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                pass

        async def append(conn, key, kind, ply, data):
            events.append((kind, ply, data))
            return True

        async def request(model, prompt, summary, *, total_timeout):
            text = "e2e4" if model == "a" else "GG"
            return providers.ProviderResult(text, 1, {"input_tokens": 1, "output_tokens": 1}, model)

        async def reviews(queue, emit, pool):
            while await queue.get() is not None:
                pass

        monkeypatch.setattr(store, "append", append)
        monkeypatch.setattr(providers, "request_move", request)
        monkeypatch.setattr(worker, "_reviews", reviews)
        game = {"white": "a", "black": "b", "start_fen": None, "moves": [], "max_calls": 2}
        await worker.execute(Connection(), uuid4(), game)
        assert [(kind, ply) for kind, ply, _ in events] == [
            ("turn", 1), ("attempt", 1), ("move", 1), ("turn", 2), ("attempt", 2), ("finished", 1)]
        assert events[-2][2]["resigned"] is True
        assert events[-1][2] == {"status": "completed", "result": "1-0", "reason": "resignation",
                                 "resigned_color": "black"}

    asyncio.run(scenario())


def test_reviews_do_not_block_next_turn_and_historical_adjudication_is_ignored(monkeypatch):
    async def no_progress(*_):
        return None
    monkeypatch.setattr(recovery, "load", no_progress)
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

        async def reviews(queue, emit, pool):
            assert await queue.get() == (1, "before", "move")
            reviewed.set()
            await release.wait()
            assert await queue.get() is None

        async def append(conn, key, kind, ply, data):
            emitted.append((kind, data))
            return True

        async def play(white, black, start_fen, moves, max_calls, emit, on_move, *, resume, time_control, model_settings,
                       position_only, prompt_variant, auto_opening):
            assert time_control == {"initial_ms": 900000, "increment_ms": 0}
            assert model_settings is None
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


@pytest.mark.skipif(not os.getenv("ARENA_TEST_DATABASE_URL"), reason="requires a disposable PostgreSQL database")
def test_cancel_queued_and_terminal_state_boundaries():
    async def scenario():
        schema = "arena_test_" + uuid4().hex
        admin = create_async_engine(os.environ["ARENA_TEST_DATABASE_URL"])
        db = create_async_engine(os.environ["ARENA_TEST_DATABASE_URL"], connect_args={"server_settings": {"search_path": schema}})
        config = {"white": "a", "black": "b", "settings": {}}
        try:
            async with admin.begin() as conn:
                await conn.execute(sa.schema.CreateSchema(schema))
            async with db.begin() as conn:
                for table in (store.matches, store.events):
                    await conn.run_sync(table.create)
                queued = await store.enqueue(conn, [config])
                finished = await store.enqueue(conn, [config])
                assert await store.cancel_match(conn, uuid4()) == (None, False)
                assert await store.cancel_match(conn, queued) == ("interrupted", True)
                assert await store.cancel_match(conn, queued) == ("interrupted", False)
                row = await worker.claim(conn)
                assert row.id == finished
                assert await store.append(conn, finished, "finished", 0, {"status": "completed", "result": "1-0", "reason": "checkmate"})
                assert await store.cancel_match(conn, finished) == ("completed", False)
                assert not await store.append(conn, queued, "turn", 1, {})
                assert await worker.claim(conn) is None
            async with db.connect() as conn:
                _, games = await store.snapshots(conn, queued)
                assert [(e["seq"], e["type"], e["data"]) for e in games[0]["events"]] == [
                    (1, "finished", {"status": "interrupted", "result": "*", "reason": "operator_cancelled"})
                ]
                _, games = await store.snapshots(conn, finished)
                assert [(e["seq"], e["type"]) for e in games[0]["events"]] == [(1, "finished")]
                page = await store.list_matches(conn, limit=10, offset=0, status="interrupted")
                assert [(m["id"], m["reason"]) for m in page["matches"]] == [(str(queued), "operator_cancelled")]
                assert not (await store.list_matches(conn, limit=10, offset=0, active=True))["matches"]

            async with db.begin() as conn:
                retired = await store.enqueue(conn, [config], mode="retired")
                assert await store.snapshots(conn, retired, study=True) == (None, [])
                row = await worker.claim(conn)
            async with db.connect() as conn:
                await worker.execute(conn, row.id, row.config, mode=row.mode)
                _, games = await store.snapshots(conn, row.id)
                assert games[0]["status"] == "interrupted"
                assert [(e["type"], e["data"]["reason"]) for e in games[0]["events"]] == [
                    ("finished", "policy_changed")
                ]
        finally:
            await db.dispose()
            async with admin.begin() as conn:
                await conn.execute(sa.schema.DropSchema(schema, cascade=True, if_exists=True))
            await admin.dispose()

    asyncio.run(scenario())


@pytest.mark.skipif(not os.getenv("ARENA_TEST_DATABASE_URL"), reason="requires a disposable PostgreSQL database")
def test_cancel_running_request_preserves_other_match(monkeypatch):
    async def scenario():
        schema = "arena_test_" + uuid4().hex
        admin = create_async_engine(os.environ["ARENA_TEST_DATABASE_URL"])
        db = create_async_engine(os.environ["ARENA_TEST_DATABASE_URL"], connect_args={"server_settings": {"search_path": schema}})
        monkeypatch.setattr(worker, "engine", db)
        monkeypatch.setenv("ARENA_MATCH_CONCURRENCY", "2")
        started = asyncio.Queue()
        cancelled = asyncio.Queue()
        release = asyncio.Event()
        calls = []

        async def fake_request(model, prompt, summary, *, total_timeout):
            calls.append(model)
            started.put_nowait(model)
            try:
                await release.wait()
                raise providers.ProviderInterrupted("provider_stream_interrupted")
            except asyncio.CancelledError:
                cancelled.put_nowait(model)
                raise

        async def load_openings():
            pass

        monkeypatch.setattr(play, "CONNECTION_RETRIES", 0)
        monkeypatch.setattr(providers, "request_move", fake_request)
        monkeypatch.setattr(worker.opening_db, "load_opening_db", load_openings)
        configs = [{"white": name, "black": "gpt-6-luna", "start_fen": None, "moves": [], "max_calls": 1}
                   for name in ("gpt-6.1-terra", "gpt-6-luna")]
        task = None
        try:
            async with admin.begin() as conn:
                await conn.execute(sa.schema.CreateSchema(schema))
            async with db.begin() as conn:
                for table in (store.matches, store.events):
                    await conn.run_sync(table.create)
                keys = [await store.enqueue(conn, [config]) for config in configs]
            task = asyncio.create_task(worker.main())
            assert {await asyncio.wait_for(started.get(), 5), await asyncio.wait_for(started.get(), 5)} == {c["white"] for c in configs}
            async with db.begin() as conn:
                assert await store.cancel_match(conn, keys[0]) == ("interrupted", True)
                assert await store.cancel_match(conn, keys[0]) == ("interrupted", False)
            assert await asyncio.wait_for(cancelled.get(), 5) == configs[0]["white"]
            assert not task.done()
            release.set()

            async def other_finished():
                while True:
                    async with db.connect() as conn:
                        status = await conn.scalar(sa.select(store.matches.c.status).where(store.matches.c.id == keys[1]))
                    if status == "interrupted":
                        return
                    await asyncio.sleep(.05)

            await asyncio.wait_for(other_finished(), 5)
            async with db.connect() as conn:
                _, games = await store.snapshots(conn, keys[0])
                assert [e["type"] for e in games[0]["events"]] == ["turn", "finished"]
                assert [e["seq"] for e in games[0]["events"]] == [1, 2]
                assert games[0]["events"][-1]["data"]["reason"] == "operator_cancelled"
                _, games = await store.snapshots(conn, keys[1])
                assert [e["type"] for e in games[0]["events"]] == ["turn", "attempt", "finished"]
            assert len(calls) == 2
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
def test_claim_skips_cancellation_locked_row():
    async def scenario():
        schema = "arena_test_" + uuid4().hex
        admin = create_async_engine(os.environ["ARENA_TEST_DATABASE_URL"])
        db = create_async_engine(os.environ["ARENA_TEST_DATABASE_URL"], connect_args={"server_settings": {"search_path": schema}})
        try:
            async with admin.begin() as conn:
                await conn.execute(sa.schema.CreateSchema(schema))
            async with db.begin() as conn:
                for table in (store.matches, store.events):
                    await conn.run_sync(table.create)
                key = await store.enqueue(conn, [{"white": "a", "black": "b"}])
            async with db.begin() as cancelling:
                assert await store.cancel_match(cancelling, key) == ("interrupted", True)
                async with db.begin() as claiming:
                    assert await worker.claim(claiming) is None
            async with db.begin() as conn:
                assert await worker.claim(conn) is None
                assert await store.cancel_match(conn, key) == ("interrupted", False)
                _, games = await store.snapshots(conn, key)
                assert [(event["seq"], event["type"]) for event in games[0]["events"]] == [(1, "finished")]
        finally:
            await db.dispose()
            async with admin.begin() as conn:
                await conn.execute(sa.schema.DropSchema(schema, cascade=True, if_exists=True))
            await admin.dispose()

    asyncio.run(scenario())


@pytest.mark.skipif(not os.getenv("ARENA_TEST_DATABASE_URL"), reason="requires a disposable PostgreSQL database")
def test_cancel_and_finish_serialize_without_extra_events():
    async def scenario():
        schema = "arena_test_" + uuid4().hex
        admin = create_async_engine(os.environ["ARENA_TEST_DATABASE_URL"])
        db = create_async_engine(os.environ["ARENA_TEST_DATABASE_URL"], connect_args={"server_settings": {"search_path": schema}})
        finish_started = asyncio.Event()
        finishing = None
        try:
            async with admin.begin() as conn:
                await conn.execute(sa.schema.CreateSchema(schema))
            async with db.begin() as conn:
                for table in (store.matches, store.events):
                    await conn.run_sync(table.create)
                key = await store.enqueue(conn, [{"white": "a", "black": "b"}])
                assert (await worker.claim(conn)).id == key

            async def finish():
                async with db.begin() as conn:
                    finish_started.set()
                    return await store.append(conn, key, "finished", 0, {
                        "status": "completed", "result": "1-0", "reason": "checkmate",
                    })

            async with db.begin() as cancelling:
                assert await store.cancel_match(cancelling, key) == ("interrupted", True)
                finishing = asyncio.create_task(finish())
                await asyncio.wait_for(finish_started.wait(), 5)
            assert not await asyncio.wait_for(finishing, 5)
            async with db.begin() as conn:
                assert await store.cancel_match(conn, key) == ("interrupted", False)
                _, games = await store.snapshots(conn, key)
                assert [(event["seq"], event["type"], event["data"]["reason"]) for event in games[0]["events"]] == [
                    (1, "finished", "operator_cancelled")
                ]
        finally:
            if finishing is not None and not finishing.done():
                finishing.cancel()
                await asyncio.gather(finishing, return_exceptions=True)
            await db.dispose()
            async with admin.begin() as conn:
                await conn.execute(sa.schema.DropSchema(schema, cascade=True, if_exists=True))
            await admin.dispose()

    asyncio.run(scenario())


@pytest.mark.skipif(not os.getenv("ARENA_TEST_DATABASE_URL"), reason="requires a disposable PostgreSQL database")
def test_interrupted_match_continues_in_place_and_model_limit_holds(monkeypatch):
    async def scenario():
        schema = "arena_test_" + uuid4().hex
        admin = create_async_engine(os.environ["ARENA_TEST_DATABASE_URL"])
        db = create_async_engine(os.environ["ARENA_TEST_DATABASE_URL"], connect_args={"server_settings": {"search_path": schema}})
        config = {"white": "a", "black": "b", "start_fen": None, "moves": ["f2f3"], "max_calls": 9,
                  "settings": {"time_control": {"initial_ms": 60000, "increment_ms": 0}}}
        answers = iter(["e7e5", providers.ProviderInterrupted("provider_stream_interrupted", detail="http_500"), "g2g4", "d8h4"])
        prompts = []

        async def request(model, prompt, summary, **options):
            prompts.append((model, prompt))
            answer = next(answers)
            if isinstance(answer, Exception):
                raise answer
            return providers.ProviderResult(answer, 1, {}, "v")

        class Engine:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def evaluate(self, board, move):
                yield {"stage": "final"}
        monkeypatch.setattr(play, "CONNECTION_RETRIES", 0)
        monkeypatch.setattr(providers, "request_move", request)
        monkeypatch.setattr(worker, "Reviewer", Engine)
        try:
            async with admin.begin() as conn:
                await conn.execute(sa.schema.CreateSchema(schema))
            async with db.begin() as conn:
                for table in (store.matches, store.events):
                    await conn.run_sync(table.create)
                key = await store.enqueue(conn, [config])

            async def run():
                async with db.connect() as conn:
                    async with conn.begin():
                        row = await worker.claim(conn)
                    assert row.id == key
                    await worker.execute(conn, row.id, row.config)
                async with db.connect() as conn:
                    return (await store.snapshots(conn, key))[1][0]

            game = await run()
            assert game["status"] == "interrupted"
            assert [e["data"] for e in game["events"] if e["type"] == "attempt"][-1]["failures"][0]["detail"] == "http_500"
            async with db.begin() as conn:
                await recovery.resume(conn, key)
            with pytest.raises(recovery.CannotResume):
                async with db.begin() as conn:
                    await recovery.resume(conn, key)
            game = await run()
            kinds = [e["type"] for e in game["events"]]
            assert game["status"] == "completed" and kinds.count("finished") == 1 and kinds[-1] == "finished"
            assert [e["data"]["reason"] for e in game["events"] if e["type"] == "resumed"] == ["provider_stream_interrupted"]
            assert [(e["ply"], e["data"]["uci"]) for e in game["events"] if e["type"] == "move"] == [
                (1, "e7e5"), (2, "g2g4"), (3, "d8h4")]
            assert game["events"][-1]["data"]["result"] == "0-1"
            # The move asked for again sees exactly what the lost request saw.
            assert prompts[1] == prompts[2]

            monkeypatch.setenv("ARENA_MODEL_MATCH_LIMITS", "a=1")
            async with db.begin() as conn:
                first = await store.enqueue(conn, [config])
                assert (await worker.claim(conn)).id == first
                await store.enqueue(conn, [{**config, "white": "c", "black": "a"}])
                other = await store.enqueue(conn, [{**config, "white": "c"}])
                assert (await worker.claim(conn)).id == other
                assert await worker.claim(conn) is None
        finally:
            await db.dispose()
            async with admin.begin() as conn:
                await conn.execute(sa.schema.DropSchema(schema, cascade=True, if_exists=True))
            await admin.dispose()
    asyncio.run(scenario())


def test_progress_keeps_an_ambiguous_answer_for_the_next_request():
    log = [("turn", 1, {}), ("attempt", 1, {"error": "format", "ambiguous_move": "Nc3"})]
    resumed = recovery.progress(log)
    assert (resumed["errors"], resumed["ambiguous_move"], resumed["illegal_move"]) == (["format"], "Nc3", None)


def test_progress_restores_the_start_of_the_interrupted_turn():
    def clock(white, black):
        return {"clock_ms": {"white": white, "black": black}}
    log = [("turn", 1, clock(100, 100)), ("attempt", 1, {"error": None, **clock(90, 100)}), ("move", 1, {"uci": "e2e4", "color": "white"}),
           ("turn", 2, clock(90, 100)), ("review", 1, {"stage": "preview"}),
           ("attempt", 2, {"error": "illegal", "illegal_move": "e7e4", **clock(90, 80)}), ("turn", 2, clock(90, 80)),
           ("attempt", 2, {"error": "provider_stream_interrupted", **clock(90, 10)}), ("resumed", 0, clock(90, 10))]
    assert recovery.progress(log) == {"moves": ["e2e4"], "clock_ms": {"white": 90, "black": 80}, "calls": 2,
                                      "errors": ["illegal"], "reviewed": set(), "restarts": 0,
                                      "spent_ms": {"white": 10}, "illegal_move": "e7e4", "ambiguous_move": None}
    assert recovery.progress([]) is None


@pytest.mark.parametrize("value", ["a", "a=0", "=2", "a=x"])
def test_model_limits_reject_invalid_values(monkeypatch, value):
    monkeypatch.setenv("ARENA_MODEL_MATCH_LIMITS", value)
    with pytest.raises(ValueError):
        worker.model_limits()


def test_connection_lost_after_output_is_retried_once_off_the_clock(monkeypatch):
    monkeypatch.setattr(play, "RATE_LIMIT_DELAYS", (0, 0))
    calls, seen = [], []

    async def request(model, prompt, summary, **options):
        calls.append(model)
        await summary("thinking")
        await asyncio.sleep(.1)
        if len(calls) == 1:
            raise providers.ProviderInterrupted("provider_stream_interrupted", detail="ReadError")
        return providers.ProviderResult("e2e4", 1, {}, "v")

    async def emit(kind, ply, data):
        seen.append(data["text"])
    monkeypatch.setattr(providers, "request_move", request)
    response, error, elapsed, _, trace = asyncio.run(play._request("m", "p", {}, emit, 1, 5))
    assert response.text == "e2e4" and error is None and elapsed < .18
    assert "".join(seen) == "thinking\n\nthinking"
    assert [(f["reason"], f["detail"]) for f in trace["failures"]] == [("provider_stream_interrupted", "ReadError")]


@pytest.mark.parametrize("provider,reason,calls", [("meta", "provider_timeout", 2), ("google", "time_forfeit", 1)])
def test_request_that_was_never_answered_cannot_lose_on_time(monkeypatch, provider, reason, calls):
    monkeypatch.setattr(play, "RATE_LIMIT_DELAYS", (0, 0))
    asked, events = [], []

    async def request(model, prompt, summary, **options):
        asked.append(model)
        await asyncio.sleep(5)

    async def emit(kind, ply, data):
        events.append((kind, data))
    monkeypatch.setattr(providers, "request_move", request)
    runtime = {"id": "m", "provider": provider, "api_model_id": "m", "reasoning_effort": "medium"}
    outcome = asyncio.run(play.play("m", "m", None, [], 9, emit, lambda *_: None, time_control={"initial_ms": 50},
                                    model_settings={"white": runtime, "black": runtime}))
    assert outcome["reason"] == reason and len(asked) == calls
    # A failure by the provider leaves the clock where the turn began.
    assert outcome["clock_ms"] == {"white": 50 if provider == "meta" else 0, "black": 50}
    assert [data["state"] for kind, data in events if kind == "retry"] == (["waiting", "asking"] if calls == 2 else [])


@pytest.mark.skipif(not os.getenv("ARENA_TEST_DATABASE_URL"), reason="requires a disposable PostgreSQL database")
def test_game_survives_worker_restarts_without_an_operator(monkeypatch):
    async def scenario():
        schema = "arena_test_" + uuid4().hex
        admin = create_async_engine(os.environ["ARENA_TEST_DATABASE_URL"])
        db = create_async_engine(os.environ["ARENA_TEST_DATABASE_URL"], connect_args={"server_settings": {"search_path": schema}})
        monkeypatch.setattr(worker, "engine", db)
        line = ["f2f3", "e7e5", "g2g4", "d8h4"]
        asked, stuck = [], asyncio.Event()

        async def request(model, prompt, summary, **options):
            asked.append(model)
            if len(asked) in (2, 4):  # the worker dies while black, then white, is thinking
                stuck.set()
                await asyncio.Event().wait()
            return providers.ProviderResult(line[len([m for i, m in enumerate(asked, 1) if i not in (2, 4)]) - 1], 1, {}, "v")

        async def load_openings():
            pass

        class Engine:
            def __enter__(self):
                return self

            def __exit__(self, *_):
                pass

            def evaluate(self, board, move):
                yield {"stage": "final"}
        monkeypatch.setattr(worker, "Reviewer", Engine)
        monkeypatch.setattr(worker.opening_db, "load_opening_db", load_openings)
        monkeypatch.setattr(providers, "request_move", request)
        task = None
        try:
            async with admin.begin() as conn:
                await conn.execute(sa.schema.CreateSchema(schema))
            async with db.begin() as conn:
                for table in (store.matches, store.events):
                    await conn.run_sync(table.create)
                key = await store.enqueue(conn, [{"white": "a", "black": "b", "start_fen": None, "moves": [], "max_calls": 4,
                                                  "settings": {"time_control": {"initial_ms": 60000}}}])
            for _ in range(2):
                task = asyncio.create_task(worker.main())
                await asyncio.wait_for(stuck.wait(), 5)
                stuck.clear()
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            task = asyncio.create_task(worker.main())
            for _ in range(100):
                async with db.connect() as conn:
                    game = (await store.snapshots(conn, key))[1][0]
                if game["status"] == "completed":
                    break
                await asyncio.sleep(.05)
            kinds = [e["type"] for e in game["events"]]
            assert game["status"] == "completed" and kinds[-1] == "finished" and kinds.count("resumed") == 2
            assert [(e["ply"], e["data"]["uci"]) for e in game["events"] if e["type"] == "move"] == list(enumerate(line, 1))
            assert asked == ["a", "b", "b", "a", "a", "b"]
        finally:
            if task is not None:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            await db.dispose()
            async with admin.begin() as conn:
                await conn.execute(sa.schema.DropSchema(schema, cascade=True, if_exists=True))
            await admin.dispose()
    asyncio.run(scenario())
