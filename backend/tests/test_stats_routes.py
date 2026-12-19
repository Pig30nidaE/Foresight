import asyncio
import threading
import weakref

from fastapi import FastAPI, HTTPException
from httpx import ASGITransport, AsyncClient
import pytest

import app.api.routes.games as games_route
import app.api.routes.stats as stats_route
from app.api.routes.stats import router as stats_router
from app.features.dashboard.services.tactical_jobs import TacticalJobStore
from app.models.schemas import GameSummary


@pytest.fixture()
def app():
    app = FastAPI()
    app.include_router(stats_router, prefix="/api/v1/stats")
    return app


@pytest.mark.asyncio
async def test_concurrent_tactical_requests_share_only_the_matching_analysis(app, monkeypatch):
    calls = []
    ready = asyncio.Event()
    release = asyncio.Event()

    async def load(platform, username, tc, limit, since, until):
        calls.append(until)
        if until is None:
            ready.set()
            await release.wait()
        return []

    monkeypatch.setattr(stats_route, "load_games", load)
    monkeypatch.setattr(stats_route, "tactical_job_store", TacticalJobStore())
    path = "/api/v1/stats/tactical-patterns/lichess/test"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        primary = asyncio.create_task(client.get(path))
        await asyncio.wait_for(ready.wait(), 2)
        duplicate = asyncio.create_task(client.get(path))
        try:
            distinct = await asyncio.wait_for(client.get(path, params={"until_ms": 0}), 2)
            assert distinct.status_code == 200
            assert (await client.get(f"{path}/progress")).json()["status"] == "running"
        finally:
            release.set()
        first, second = await asyncio.wait_for(asyncio.gather(primary, duplicate), 2)
        assert first.status_code == second.status_code == 200
        assert first.json() == second.json()
        assert calls == [None, 0]
        assert (await client.get(f"{path}/progress")).json()["status"] == "completed"


@pytest.mark.asyncio
@pytest.mark.parametrize("status", [404, 429, 502, 504])
async def test_tactical_waiter_receives_the_same_provider_error(app, monkeypatch, status):
    started, release = asyncio.Event(), asyncio.Event()
    calls = 0

    async def load(*args):
        nonlocal calls
        calls += 1
        started.set()
        await release.wait()
        raise HTTPException(status, "Provider error", headers={"Retry-After": "42"} if status == 429 else None)

    monkeypatch.setattr(stats_route, "load_games", load)
    monkeypatch.setattr(stats_route, "tactical_job_store", TacticalJobStore())
    path = "/api/v1/stats/tactical-patterns/lichess/test"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        leader = asyncio.create_task(client.get(path))
        await asyncio.wait_for(started.wait(), 2)
        asyncio.get_running_loop().call_soon(release.set)
        waiter = await asyncio.wait_for(client.get(path), 2)
        first = await leader
    assert calls == 1 and first.status_code == waiter.status_code == status
    assert first.json() == waiter.json()
    assert first.headers.get("retry-after") == waiter.headers.get("retry-after") == ("42" if status == 429 else None)


@pytest.mark.asyncio
async def test_expired_tactical_fetch_cannot_complete_over_a_newer_window(app, monkeypatch):
    started, release = asyncio.Event(), asyncio.Event()

    async def load(*args):
        if not started.is_set():
            started.set()
            await release.wait()
        return []

    store = TacticalJobStore()
    monkeypatch.setattr(stats_route, "load_games", load)
    monkeypatch.setattr(stats_route, "tactical_job_store", store)
    path = "/api/v1/stats/tactical-patterns/lichess/test"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        leader = asyncio.create_task(client.get(path))
        await asyncio.wait_for(started.wait(), 2)
        try:
            progress = (await client.get(f"{path}/progress")).json()
            store.active(progress["request_key"]).updated_at -= stats_route.TACTICAL_STALE_SEC
            assert (await client.get(f"{path}/progress")).json()["status"] == "failed"
            assert (await client.get(path)).status_code == 200
            replacement = (await client.get(f"{path}/progress")).json()
        finally:
            release.set()
        assert (await leader).status_code == 504
        assert replacement["job_id"] != progress["job_id"]
        assert replacement["status"] == "completed"
        assert (await client.get(f"{path}/progress")).json() == replacement


@pytest.mark.asyncio
async def test_cancelled_tactical_request_can_restart_immediately(app, monkeypatch):
    ready = asyncio.Event()

    async def load(*args):
        if not ready.is_set():
            ready.set()
            await asyncio.Event().wait()
        return []

    monkeypatch.setattr(stats_route, "load_games", load)
    monkeypatch.setattr(stats_route, "tactical_job_store", TacticalJobStore())
    path = "/api/v1/stats/tactical-patterns/lichess/test"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        primary = asyncio.create_task(client.get(path))
        await asyncio.wait_for(ready.wait(), 2)
        primary.cancel()
        with pytest.raises(asyncio.CancelledError):
            await primary
        failed = (await client.get(f"{path}/progress")).json()
        assert failed["status"] == "failed"
        assert (await asyncio.wait_for(client.get(path), 2)).status_code == 200
        retry = (await client.get(f"{path}/progress")).json()
        assert retry["status"] == "completed" and retry["job_id"] != failed["job_id"]


@pytest.mark.asyncio
async def test_cancelled_tactical_worker_stops_before_parsing_the_next_game(app, monkeypatch):
    started, finished = asyncio.Event(), asyncio.Event()
    release = threading.Event()
    loop = asyncio.get_running_loop()
    parsed = []
    original = stats_route.tactical_svc.analyze

    async def load(*args):
        return [sample_game(i) for i in range(10)]

    def parse(pgn):
        parsed.append(pgn)
        loop.call_soon_threadsafe(started.set)
        assert release.wait(2)
        return False

    def analyze(*args, **kwargs):
        try:
            return original(*args, **kwargs)
        finally:
            loop.call_soon_threadsafe(finished.set)

    monkeypatch.setattr(stats_route, "load_games", load)
    monkeypatch.setattr(stats_route, "tactical_job_store", TacticalJobStore())
    monkeypatch.setattr(stats_route.tactical_svc, "_has_iqp", parse)
    monkeypatch.setattr(stats_route.tactical_svc, "analyze", analyze)
    path = "/api/v1/stats/tactical-patterns/lichess/test"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        task = asyncio.create_task(client.get(path, params={"time_class": "bullet"}))
        try:
            await asyncio.wait_for(started.wait(), 2)
            task.cancel()
            with pytest.raises(asyncio.CancelledError):
                await task
        finally:
            release.set()
        await asyncio.wait_for(finished.wait(), 2)
        assert len(parsed) == 1
        progress = await client.get(f"{path}/progress", params={"time_class": "bullet"})
        assert progress.json()["status"] == "failed" and progress.json()["analyzed_games"] == 0


def test_timed_out_worker_cannot_overwrite_its_replacement():
    store = TacticalJobStore()
    first = store.create_job("a", "user", "lichess", "blitz", 100)
    store.fail_job(first, "timeout")
    retry = store.create_job("a", "user", "lichess", "blitz", 100)
    first.advance(90, "analyzing", "late", 90, 100)
    store.complete_job(first, {"stale": True}, 100)
    assert first.status == "failed" and first.error == "timeout"
    assert store.active("a") is retry
    store.complete_job(retry, {"ok": True}, 50)
    assert store.last_progress("a")["total_games"] == 50


def test_bounded_progress_history_releases_results_but_not_active_requests():
    class Result:
        pass

    store = TacticalJobStore(history_size=2)
    running = store.create_job("running", "user", "lichess", "blitz", 100)
    refs = weakref.WeakSet()
    for key in ["a", "b", "c", "b"]:
        result = Result()
        refs.add(result)
        store.complete_job(store.create_job(key, key, "lichess", "blitz", 100), result, 100)
    del result
    assert not refs
    assert store.active("running") is running
    assert store.last_progress("a") is None
    assert store.last_progress("b")["status"] == store.last_progress("c")["status"] == "completed"


@pytest.mark.anyio
async def test_tactical_error_does_not_echo_private_details_in_progress(app, monkeypatch, caplog):
    async def failed_load(*args, **kwargs):
        raise RuntimeError("private provider diagnostics")

    monkeypatch.setattr(stats_route, "load_games", failed_load)
    monkeypatch.setattr(stats_route, "tactical_job_store", TacticalJobStore())
    path = "/api/v1/stats/tactical-patterns/lichess/test"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        failure = await client.get(path)
        progress = await client.get(f"{path}/progress")
    assert failure.status_code == 500
    assert progress.json()["status"] == "failed"
    assert progress.json()["error"] == failure.json()["detail"]
    assert "private provider" not in failure.text + progress.text + caplog.text


def sample_game(i, *, black=False, opening="Sicilian: Open"):
    return GameSummary(
        game_id=str(i), platform="chess.com", time_class="bullet", opening_eco="B20", opening_name=opening,
        white="opponent" if black else "Any_Hogs", black="any_hogs" if black else "opponent",
        pgn="1. e4 (1. d4 d5) c5 *", result="loss" if i % 2 else "win", url=f"https://game.test/{i}",
    )


@pytest.mark.anyio
async def test_first_moves_use_each_players_mainline_reply(app, monkeypatch):
    async def games(*args, **kwargs):
        return [sample_game(i, black=i >= 5) for i in range(12)]

    monkeypatch.setattr(games_route.chessdotcom_svc, "get_recent_games", games)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        resp = await client.get("/api/v1/stats/first-moves/chess.com/any_hogs?time_class=bullet")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total_games"] == 12
    assert [(row["eco"], row["games"], row["wins"]) for row in data["white"]] == [("e4", 5, 3)]
    assert [(row["eco"], row["games"], row["wins"]) for row in data["black"]] == [("c5", 7, 3)]


@pytest.mark.anyio
async def test_opening_tree_bounds_links_but_counts_every_matching_game(app, monkeypatch):
    async def games(*args, **kwargs):
        return [sample_game(i) for i in range(24)] + [sample_game(24, opening="Sicilian: Closed"),
                                                      sample_game(25, black=True)]

    monkeypatch.setattr(games_route.chessdotcom_svc, "get_recent_games", games)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        path = "/api/v1/stats/opening-tree/chess.com/any_hogs?time_class=bullet"
        parent, = (await client.get(path + "&side=white")).json()
        other, = (await client.get(path + "&side=black")).json()
    assert (parent["name"], parent["games"], parent["wins"], parent["win_rate"]) == ("Sicilian", 25, 13, 52)
    first, second = parent["children"]
    assert (first["games"], second["games"]) == (24, 1)
    assert [row["url"] for row in parent["top_games"]] == [f"https://game.test/{i}" for i in range(20)]
    assert first["top_games"] == parent["top_games"]
    assert second["top_games"][0]["url"].endswith("/24")
    assert (other["games"], other["losses"]) == (1, 1)


@pytest.mark.anyio
async def test_time_pressure_respects_increment_elapsed_time_and_missing_clocks(app, monkeypatch):
    game = sample_game(0)
    game.pgn = (
        '[TimeControl "180+2"]\n\n'
        '1. e4 {[%clk 0:00:30]} (1. d4 {[%clk 0:00:01]}) e5 {[%clk 0:00:03]} '
        '2. Nf3 {[%clk 0:00:31]} Nc6 3. Bb5 a6 4. Ba4 {[%clk 0:00:12]} Nf6 '
        '5. O-O {[%clk 0:00:10]} {[%emt 0:00:02.5]} *'
    )
    game.move_analysis = [{}, {}, {}, {}, {}, {}, {"judgment": {"name": "Mistake"}}, {},
                          {"judgment": {"name": "Blunder"}}]

    async def games(*args, **kwargs):
        return [game, sample_game(1)]

    monkeypatch.setattr(stats_route, "load_games", games)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        data = (await client.get("/api/v1/stats/time-pressure/lichess/any_hogs")).json()
    assert (data["total_games"], data["games_with_clock"]) == (2, 1)
    mine = data["overall"]["mine"]
    assert (mine["total_moves"], mine["pressure_moves"], mine["avg_time_spent"]) == (4, 2, 1.75)
    assert mine["under_pressure_quality"]["blunder_under_pressure_ratio"] == 0.5
    assert [row["avg_time_spent"] for row in data["per_move"]] == [None, 1, None, 2.5]


@pytest.mark.anyio
async def test_time_pressure_omits_unattributed_clocks_and_limits_chart_not_overall(app, monkeypatch):
    game = sample_game(0, black=True)
    game.pgn = ('[SetUp "1"]\n[FEN "4k3/8/8/8/8/8/8/4K3 b - - 0 40"]\n\n'
                '40... Kd7 {[%clk 0:00:30]} 41. Kd2 Ke6 {[%clk 0:00:11]} *')

    async def games(*args, **kwargs):
        return [game]

    monkeypatch.setattr(stats_route, "load_games", games)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        path = "/api/v1/stats/time-pressure/lichess/"
        data = (await client.get(path + "Any_Hogs")).json()
        for name in ("opponent", "absent"):
            empty = (await client.get(path + name)).json()
            assert empty["games_with_clock"] == 0 and empty["overall"] == {}
    assert data["overall"]["mine"]["pressure_ratio"] == 0.5
    assert data["by_phase"][0]["phase"] == "endgame"
    assert data["per_move"] == [{"move_number": 40, "games": 1, "pressure_pct": 0, "avg_time_spent": None}]