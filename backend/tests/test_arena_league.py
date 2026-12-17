import asyncio
from collections import Counter
import os
from uuid import uuid4

import chess
import pytest
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import create_async_engine

from app.features.arena import league, play, providers, store
from app.features.arena.provider_adapters import session


@pytest.mark.parametrize("count", [3, 6, 7])
def test_every_pair_meets_once_with_balanced_colours(count):
    models = [f"m{i}" for i in range(count)]
    pairs = league.pairings(models)
    assert len({frozenset(pair) for pair in pairs}) == len(pairs) == count * (count - 1) // 2
    whites = Counter(white for white, _ in pairs)
    assert max(whites.values()) - min(whites.values()) <= 1
    colours = {model: [white == model for white, black in pairs if model in (white, black)] for model in models}
    repeats = sum(a == b for played in colours.values() for a, b in zip(played, played[1:]))
    assert repeats == (0 if count % 2 else count - 2)


def test_standings_exclude_unscored_games():
    def game(white, black, status, result=None):
        return {"white": white, "black": black, "status": status, "result": result}
    rows = league.standings([game("a", "b", "completed", "0-1"), game("b", "c", "completed", "1/2-1/2"),
                             game("a", "c", "interrupted", "*"), game("c", "a", "running")])
    assert [(r["model"], r["points"], r["played"], r["unscored"]) for r in rows] == [
        ("b", 4, 2, 0), ("c", 1, 1, 1), ("a", 0, 1, 1)]


@pytest.mark.parametrize("failures,expected", [(2, None), (9, "provider_rate_limit")])
def test_rate_limit_is_retried_without_using_the_clock(monkeypatch, failures, expected):
    calls = []
    monkeypatch.setattr(play, "RATE_LIMIT_DELAYS", (.2, .2))

    async def request(model, prompt, summary, **options):
        calls.append(model)
        if len(calls) <= failures:
            raise providers.ProviderInterrupted("provider_rate_limit")
        return providers.ProviderResult("e2e4", 1, {}, "v")

    async def emit(*_):
        pass
    monkeypatch.setattr(providers, "request_move", request)
    response, error, elapsed, *_ = asyncio.run(play._request("m", "p", {}, emit, 1, .15))
    assert error == expected and len(calls) == 3 and elapsed < .1
    assert (response is None) == (expected is not None)


def test_each_league_game_draws_a_different_opening(monkeypatch):
    pool = [{"name": f"o{i}", "eco": "A00", "games": 1, "rank": i, "since": "s", "until": "u", "moves": ["e2e4"]}
            for i in range(30)]
    monkeypatch.setattr(league, "popular_top30", lambda: pool)
    used = Counter()
    for _ in range(30):
        used[league.next_opening(used, [])["opening_draw"]["name"]] += 1
    assert set(used.values()) == {1} and len(used) == 30
    chosen = league.resolve_openings(["o3", "o7"], [])
    for _ in range(4):
        used[league.next_opening(used, chosen)["opening_draw"]["name"]] += 1
    assert used["o3"] == used["o7"] == 3
    # A chosen opening stays usable after it has dropped out of the popular 30.
    monkeypatch.setattr(league, "popular_top30", lambda: [])
    assert league.resolve_openings(["o7"], chosen) == [chosen[1]]
    with pytest.raises(KeyError):
        league.resolve_openings(["o1"], chosen)


@pytest.mark.parametrize("provider,expected", [("google", 3), ("openai", 1)])
def test_gemini_requests_overlap_before_headers(provider, expected):
    async def run():
        admitted = []

        async def one():
            await session.wait_for_capacity({"provider": provider}, 1)
            admitted.append(1)
            await asyncio.sleep(60)
        async with session.worker_session():
            tasks = [asyncio.create_task(one()) for _ in range(5)]
            await asyncio.sleep(.05)
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        return len(admitted)
    assert asyncio.run(run()) == expected


def test_silent_provider_stall_is_retried_once_off_the_clock(monkeypatch):
    calls = []
    monkeypatch.setattr(play, "RATE_LIMIT_DELAYS", (0, 0, 0))

    async def request(model, prompt, summary, **options):
        calls.append(model)
        await asyncio.sleep(.1)
        raise providers.ProviderInterrupted("provider_timeout")

    async def emit(*_):
        pass
    monkeypatch.setattr(providers, "request_move", request)
    _, error, elapsed, *_ = asyncio.run(play._request("m", "p", {}, emit, 1, 5))
    assert error == "provider_timeout" and len(calls) == 2 and elapsed < .18


def test_replayed_game_stands_in_for_the_interrupted_one():
    from types import SimpleNamespace as Row
    rows = [Row(id="a", config={}), Row(id="b", config={}), Row(id="c", config={"replaces": "b"})]
    assert [row.id for row in league.current(rows)] == ["a", "c"]


@pytest.mark.skipif(not os.getenv("ARENA_TEST_DATABASE_URL"), reason="requires a disposable PostgreSQL database")
def test_live_boards_show_running_then_recently_played_out_matches(monkeypatch):
    monkeypatch.setattr(league.opening_db, "opening_label", lambda fen: {"eco": "C20", "name": "King's Pawn Game"})

    async def scenario():
        schema = "arena_test_" + uuid4().hex
        url = os.environ["ARENA_TEST_DATABASE_URL"]
        admin = create_async_engine(url)
        db = create_async_engine(url, connect_args={"server_settings": {"search_path": schema}})
        config = {"white": "a", "black": "b", "start_fen": chess.STARTING_FEN, "moves": ["e2e4"], "max_calls": 9,
                  "settings": {"time_control": {"initial_ms": 60000, "increment_ms": 0}, "prompt_version": "p-v1"}}
        try:
            async with admin.begin() as conn:
                await conn.execute(sa.schema.CreateSchema(schema))
            async with db.begin() as conn:
                await conn.run_sync(store.matches.create)
                await conn.run_sync(store.events.create)
                assert await league.live_boards(conn) == []
                queued, live, done, old, stopped = [await store.enqueue(conn, [config]) for _ in range(5)]
                await conn.execute(store.matches.update().where(store.matches.c.id != queued).values(status="running"))
                clock = {"white": 60000, "black": 60000}
                board = chess.Board()
                for uci in ("e2e4", "e7e5"):
                    board.push_uci(uci)
                await store.append(conn, live, "turn", 1, {"color": "black", "clock_ms": clock})
                await store.append(conn, live, "attempt", 1, {"color": "black", "clock_ms": {**clock, "black": 50000}})
                await store.append(conn, live, "move", 1, {"uci": "e7e5", "fen": board.fen()})
                for key, status in ((done, "completed"), (old, "completed"), (stopped, "interrupted")):
                    await store.append(conn, key, "finished", 0, {"status": status, "result": "1-0", "reason": "resignation"})
                await conn.execute(store.events.update().where(store.events.c.match_id == old)
                                   .values(at=sa.func.now() - 2 * league.RECENT))
                first, second = await league.live_boards(conn)
            assert (first["id"], first["ply"], first["last_move"], first["fen"]) == (str(live), 2, "e7e5", board.fen())
            assert [event["type"] for event in first["clock_events"]] == ["turn", "attempt", "move"]
            assert first["clock_events"][1]["data"]["clock_ms"]["black"] == 50000
            assert first["timed"] and first["opening"] == "King's Pawn Game"
            assert (second["id"], second["result"], second["last_move"]) == (str(done), "1-0", "e2e4")
        finally:
            await db.dispose()
            async with admin.begin() as conn:
                await conn.execute(sa.schema.DropSchema(schema, cascade=True, if_exists=True))
            await admin.dispose()
    asyncio.run(scenario())
