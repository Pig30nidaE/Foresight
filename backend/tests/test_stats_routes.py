import asyncio
import weakref

from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
import pytest

import app.api.routes.games as games_route
import app.api.routes.stats as stats_route
from app.api.routes.stats import router as stats_router
from app.features.dashboard.services.tactical_jobs import TacticalJobStore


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
async def test_tactical_error_does_not_echo_private_details_in_progress(app, monkeypatch):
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
    assert "private provider" not in failure.text + progress.text


@pytest.mark.anyio
async def test_first_moves_accepts_list_rows(app, monkeypatch):
    async def fake_get_recent_games(*args, **kwargs):
        return [{"dummy": True}]

    rows = [
        {"time_class": "bullet", "white": "any_hogs", "black": "opponent"},
        {"time_class": "bullet", "white": "other", "black": "any_hogs"},
    ]

    monkeypatch.setattr(games_route.chessdotcom_svc, "get_recent_games", fake_get_recent_games)
    monkeypatch.setattr(stats_route.analysis_svc, "build_dataframe", lambda games: rows)
    monkeypatch.setattr(
        stats_route.analysis_svc,
        "get_first_move_stats",
        lambda built_rows, username: {
            "white": [{"eco": "e4", "games": 1}],
            "black": [{"eco": "c5", "games": 1}],
            "total_games": len(built_rows),
            "username": username,
        },
    )

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        resp = await client.get(
            "/api/v1/stats/first-moves/chess.com/any_hogs",
            params={"time_class": "bullet", "max_games": 100},
        )

    assert resp.status_code == 200
    data = resp.json()
    assert data["total_games"] == 2
    assert data["username"] == "any_hogs"


@pytest.mark.anyio
async def test_opening_tree_side_filter_with_list_rows(app, monkeypatch):
    async def fake_get_recent_games(*args, **kwargs):
        return [{"dummy": True}]

    rows = [
        {"white": "any_hogs", "black": "opponent", "opening_eco": "B20", "opening_name": "Sicilian"},
        {"white": "Any_Hogs", "black": "opponent2", "opening_eco": "C20", "opening_name": "King's Pawn"},
        {"white": "other", "black": "any_hogs", "opening_eco": "D00", "opening_name": "Queen's Pawn"},
    ]

    captured = {}

    def fake_get_opening_tree(filtered_rows, depth):
        captured["rows"] = filtered_rows
        captured["depth"] = depth
        return [{"games": len(filtered_rows)}]

    monkeypatch.setattr(games_route.chessdotcom_svc, "get_recent_games", fake_get_recent_games)
    monkeypatch.setattr(stats_route.analysis_svc, "build_dataframe", lambda games: rows)
    monkeypatch.setattr(stats_route.analysis_svc, "get_opening_tree", fake_get_opening_tree)

    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://testserver") as client:
        resp = await client.get(
            "/api/v1/stats/opening-tree/chess.com/any_hogs",
            params={"time_class": "bullet", "max_games": 100, "side": "white", "depth": 3},
        )

    assert resp.status_code == 200
    data = resp.json()
    assert data[0]["games"] == 2
    assert captured["depth"] == 3
    assert all(r["white"].lower() == "any_hogs" for r in captured["rows"])