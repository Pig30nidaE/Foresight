"""The league runner against an isolated schema in ARENA_TEST_DATABASE_URL."""
import asyncio
from datetime import date, datetime, time, timedelta
import os
from types import SimpleNamespace as Row
from uuid import UUID, uuid4

from fastapi import HTTPException
import pytest
from pydantic import ValidationError
import sqlalchemy as sa
from sqlalchemy.ext.asyncio import create_async_engine

from app.features.arena import league, league_runner as runner, registry, store

needs_database = pytest.mark.skipif(not os.getenv("ARENA_TEST_DATABASE_URL"), reason="requires a disposable PostgreSQL database")
TEAMS = ["a", "b", "c", "d"]


def today():
    return datetime.now(league.KST).date()


def entry(**options):
    """A league that lasts only today, so every game is due at once."""
    return league.LeagueInput(**{"starts_on": today(), "ends_on": today(), "starts_at": time(), **options})


def test_games_are_spread_evenly_over_the_days_left():
    day = date(2026, 12, 20)
    period = Row(starts_on=date(2026, 12, 19), ends_on=date(2026, 12, 28), starts_at=time())
    def started(on, count, **config):
        return [Row(config=config, created_at=datetime(on.year, on.month, on.day, 12, tzinfo=league.KST))] * count
    def counts(*args):
        return [item["games"] for item in league.schedule(*args)]
    assert counts(period, [], 45, date(2026, 12, 18)) == [5] * 5 + [4] * 5
    # One day fell behind; a team that joined added games. What is left is spread again.
    rows = started(date(2026, 12, 19), 2) + started(day, 3) + started(day, 1, replaces="x")
    plan = league.schedule(period, rows, 42, day)
    assert plan[:2] == [{"date": "2026-12-19", "games": 2, "started": 2}, {"date": "2026-12-20", "games": 5, "started": 3}]
    assert len(plan) == 10 and sum(item["games"] for item in plan) == 47
    assert counts(period, [], 3, date(2026, 12, 19)) == [1, 1, 1]
    assert counts(period, [], 7, date(2027, 1, 5)) == [7]  # past the end: no more waiting
    assert league.schedule(period, [], 0, day) == []
    for ends in (date(2026, 12, 18), date(2027, 12, 18)):
        with pytest.raises(ValidationError):
            entry(name="x", models=["a", "b"], starts_on=period.starts_on, ends_on=ends)


def test_a_league_day_runs_from_its_start_time():
    evening = Row(starts_on=date(2026, 12, 19), ends_on=date(2026, 12, 20), starts_at=time(20, 30))
    def at(*args):
        return datetime(*args, tzinfo=league.KST)
    assert league.day_of(evening, at(2026, 12, 19, 20, 29)) == date(2026, 12, 18)  # not yet
    assert league.day_of(evening, at(2026, 12, 19, 20, 30)) == date(2026, 12, 19)
    # A game that starts after midnight still belongs to the evening before.
    late = [Row(config={}, created_at=at(2026, 12, 20, 1, 0))]
    assert league.schedule(evening, late, 3, date(2026, 12, 19)) == [
        {"date": "2026-12-19", "games": 2, "started": 1}, {"date": "2026-12-20", "games": 2, "started": 0}]
    with pytest.raises(ValidationError):
        entry(name="x", models=["a", "b"], starts_at="20:30Z")


def test_remaining_pairs_follow_the_registered_teams():
    played = [Row(config={"white": "b", "black": "a"})]
    left = league.remaining(["a", "b", "c"], 1, played)
    assert {frozenset(pair) for pair in left} == {frozenset("ac"), frozenset("bc")}
    assert set(league.remaining(["a", "b"], 2, played)) == {("a", "b")}
    assert len(league.remaining(TEAMS, 1, played)) == 5  # a new team adds its own pairings
    with pytest.raises(ValidationError):
        entry(name="x", models=["a", "a"])


def database(monkeypatch, scenario):
    monkeypatch.setenv("OPENAI_API_KEY", "test")
    pool = [{"name": f"o{i}", "eco": "A00", "games": 1, "rank": i, "since": "s", "until": "u", "moves": ["e2e4"]}
            for i in range(30)]
    monkeypatch.setattr(league, "popular_top30", lambda: pool)

    async def run():
        schema, url = "arena_test_" + uuid4().hex, os.environ["ARENA_TEST_DATABASE_URL"]
        admin = create_async_engine(url)
        db = create_async_engine(url, connect_args={"server_settings": {"search_path": schema}})
        try:
            async with admin.begin() as conn:
                await conn.execute(sa.schema.CreateSchema(schema))
            async with db.begin() as conn:
                for table in (store.matches, store.events, league.leagues, registry.registry):
                    await conn.run_sync(table.create)
                await conn.execute(registry.registry.insert(), [
                    {"id": name, "provider": "openai", "api_model_id": f"gpt-{name}", "reasoning_effort": "medium",
                     "active": True} for name in TEAMS])
                await scenario(conn)
        finally:
            await db.dispose()
            async with admin.begin() as conn:
                await conn.execute(sa.schema.DropSchema(schema, cascade=True, if_exists=True))
            await admin.dispose()
    asyncio.run(run())


async def online():
    return True


async def offline():
    return False


async def games(conn, status="queued"):
    return (await conn.execute(sa.select(store.matches).where(store.matches.c.status == status)
                               .order_by(store.matches.c.study_index))).all()


async def finish(conn, row, **data):
    """Play a queued game as the worker would, up to its end."""
    await conn.execute(store.matches.update().where(store.matches.c.id == row.id).values(status="running"))
    await store.append(conn, row.id, "turn", 1, {"color": "black"})
    await store.append(conn, row.id, "finished", 0, {"status": "completed", "result": "1-0", "reason": "checkmate", **data})


async def started(conn, models, **options):
    made = await runner.create(conn, entry(name="리그", models=models, **options))
    shown = await league.snapshot(conn)  # the public table shows the registered teams before the start
    assert made["status"] == shown["status"] == "draft" and {row["model"] for row in shown["standings"]} == set(models)
    assert all(row["points"] == row["played"] == 0 for row in shown["standings"])
    await runner.advance(conn, online)
    assert not await games(conn)  # a draft costs nothing
    return UUID((await runner.set_status(conn, UUID(made["id"]), "running"))["id"])


@needs_database
def test_league_plays_itself_one_game_per_team(monkeypatch):
    async def scenario(conn):
        key = await started(conn, TEAMS)
        table = await league.snapshot(conn)
        assert [row["total"] for row in table["standings"]] == [3] * 4 and table["games"] == 6 and not table["matches"]
        await runner.advance(conn, offline)
        assert not await games(conn)
        for _ in range(3):
            await runner.advance(conn, online)
            await runner.advance(conn, online)  # nobody is free, so nothing is added
            queued = await games(conn)
            assert len(queued) == 2 and len({row.config[side] for row in queued for side in ("white", "black")}) == 4
            for row in queued:
                await finish(conn, row)
        await runner.advance(conn, online)
        assert not await games(conn)
        done = await games(conn, "completed")
        assert len({frozenset((r.config["white"], r.config["black"])) for r in done}) == len(done) == 6
        assert len({r.config["opening_draw"]["name"] for r in done}) == 6
        assert done[0].config["settings"]["time_control"] and done[0].config["settings"]["prompt_variant"] == "visual"
        seen = (await runner.listing(conn))[0]
        assert (seen["finished"], seen["remaining"], seen["stopped"]) == (6, 0, [])
        following = await runner.create(conn, entry(name="다음", models=["a", "b"]))
        assert [item["id"] for item in await league.history(conn)] == [following["id"], str(key)]
        # One transaction has one now(), so the first league needs an earlier start of its own.
        await conn.execute(league.leagues.update().where(league.leagues.c.id == key)
                           .values(started_at=sa.func.now() - timedelta(days=1)))
        await runner.set_status(conn, UUID(following["id"]), "running")
        await runner.create(conn, entry(name="그다음", models=["c", "d"]))
        assert (await league.snapshot(conn))["id"] == following["id"]  # the league under way stays on show
    database(monkeypatch, scenario)


@needs_database
def test_lost_games_resume_and_a_broken_provider_only_holds_its_team(monkeypatch):
    async def scenario(conn):
        key = await started(conn, ["a", "b", "c"])
        await runner.advance(conn, online)
        lost = (await games(conn))[0]
        await finish(conn, lost, status="interrupted", result="*", reason="provider_timeout")
        await runner.advance(conn, online)
        assert not await games(conn)  # waits before trying again, and keeps both teams free for it
        await conn.execute(store.events.update().values(at=sa.func.now() - timedelta(minutes=1)))
        await runner.advance(conn, online)
        assert [row.id for row in await games(conn)] == [lost.id]

        # After e2e4 black is to move, so black's provider is the one that refuses payment.
        await finish(conn, lost, status="interrupted", result="*", reason="provider_quota")
        seen = (await runner.listing(conn))[0]
        assert seen["stopped"][0]["held"] == lost.config["black"] and not seen["stopped"][0]["retry_at"]
        await runner.advance(conn, online)
        (other,) = await games(conn)
        assert lost.config["black"] not in (other.config["white"], other.config["black"])

        await runner.resume(conn, key, lost.id)
        assert {row.id for row in await games(conn)} == {lost.id, other.id}
        await finish(conn, lost, status="interrupted", result="*", reason="provider_quota")
        again = await runner.replay(conn, key, lost.id)
        assert not again["stopped"] and again["queued"] == 2
        fresh = next(row for row in await games(conn) if row.id != other.id)
        assert fresh.config["replaces"] == str(lost.id) and fresh.config["opening_draw"] == lost.config["opening_draw"]
        with pytest.raises(HTTPException):
            await runner.replay(conn, key, lost.id)
    database(monkeypatch, scenario)


@needs_database
def test_resuming_the_same_move_gives_up(monkeypatch):
    async def scenario(conn):
        await started(conn, ["a", "b"])
        await runner.advance(conn, online)
        for _ in range(runner.MAX_RESUMES + 1):
            (row,) = await games(conn)
            await finish(conn, row, status="interrupted", result="*", reason="provider_timeout")
            await conn.execute(store.events.update().values(at=sa.func.now() - timedelta(days=1)))
            await runner.advance(conn, online)
        assert not await games(conn)
        assert (await runner.listing(conn))[0]["stopped"][0]["held"] == row.config["black"]
    database(monkeypatch, scenario)


@needs_database
def test_teams_can_change_and_a_pause_takes_back_unstarted_games(monkeypatch):
    async def scenario(conn):
        key = await started(conn, ["a", "b", "c"])
        await runner.advance(conn, online)
        (first,) = await games(conn)
        gone = first.config["white"]
        stay = [name for name in TEAMS if name != gone]
        seen = await runner.update(conn, key, entry(name="새 이름", models=stay, openings=["o4"]))
        assert seen["openings"] == ["o4"]
        assert seen["name"] == "새 이름" and seen["queued"] == 0 and seen["remaining"] == 3
        await runner.advance(conn, online)
        (second,) = await games(conn)
        assert second.config["opening_draw"]["name"] == "o4" and "moves" not in second.config["opening_draw"]
        with pytest.raises(HTTPException):
            await runner.update(conn, key, entry(name="x", models=stay, openings=["unknown"]))
        assert gone not in (second.config["white"], second.config["black"])
        assert (await runner.set_status(conn, key, "paused"))["queued"] == 0
        await runner.advance(conn, online)
        assert not await games(conn)
        assert len((await league.snapshot(conn))["standings"]) == 3
        with pytest.raises(HTTPException):
            await runner.update(conn, key, entry(name="x", models=stay, benchmark="strength"))
        with pytest.raises(HTTPException):
            await runner.update(conn, key, entry(name="x", models=["a", "unknown"]))
        await conn.execute(registry.registry.update().where(registry.registry.c.id == stay[0]).values(active=False))
        await runner.set_status(conn, key, "running")
        await runner.advance(conn, online)
        (third,) = await games(conn)
        assert stay[0] not in (third.config["white"], third.config["black"])  # a team that is off waits
    database(monkeypatch, scenario)


@needs_database
def test_each_day_starts_only_its_share(monkeypatch):
    async def scenario(conn):
        key = await started(conn, TEAMS, starts_on=today() + timedelta(days=1), ends_on=today() + timedelta(days=3))
        await runner.advance(conn, online)
        assert not await games(conn)  # the first day has not come yet
        assert [item["games"] for item in (await league.snapshot(conn))["schedule"]] == [2, 2, 2]
        await runner.update(conn, key, entry(name="x", models=TEAMS, starts_on=today(), ends_on=today() + timedelta(days=5)))
        await runner.advance(conn, online)
        (first,) = await games(conn)  # two pairs are free, but six games in six days make one a day
        await finish(conn, first)
        await runner.advance(conn, online)
        assert not await games(conn)
        await conn.execute(store.matches.update().values(created_at=sa.func.now() - timedelta(days=1)))
        await runner.advance(conn, online)
        assert len(await games(conn)) == 1
        assert (await runner.listing(conn))[0]["schedule"][1] == {"date": today().isoformat(), "games": 1, "started": 1}
    database(monkeypatch, scenario)
