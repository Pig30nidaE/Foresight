import asyncio
from datetime import datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from filelock import Timeout

from app.features.arena import api, opening_jobs as jobs


def test_month_end_in_korean_time_preserves_original_day():
    plan = jobs.Schedule(frequency="monthly", start_at="2028-01-30T16:00:00Z")
    feb = plan.next_after(plan.start_at)
    assert feb == datetime(2028, 2, 29, 1, tzinfo=jobs.KST)
    assert plan.next_after(feb) == datetime(2028, 3, 31, 1, tzinfo=jobs.KST)
    assert plan.next_after(datetime(2028, 12, 31, 2, tzinfo=jobs.KST)) == datetime(2029, 1, 31, 1, tzinfo=jobs.KST)


@pytest.mark.asyncio
async def test_admin_gate_schedule_cancel_and_manual_refresh(tmp_path, monkeypatch):
    scheduler = jobs.OpeningJobs(tmp_path)
    monkeypatch.setattr(api, "opening_jobs", scheduler)
    token = "a" * 32
    monkeypatch.setenv("ARENA_ADMIN_TOKEN", token)
    monkeypatch.setenv("ARENA_LOCAL_ADMIN", "1")
    headers = {"Authorization": f"Bearer {token}"}
    app = FastAPI()
    app.include_router(api.router)
    url = "/admin/openings"
    entered, finish = asyncio.Event(), asyncio.Event()

    async def collect():
        entered.set()
        await finish.wait()
        return {"count": 30, "since": "2026-01", "until": "2026-01"}

    monkeypatch.setattr(jobs, "collect_popular_openings", collect)
    async with scheduler.lifespan(), httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://localhost") as client:
        then = datetime.now(jobs.KST) + timedelta(days=1)
        plan = {"frequency": "weekly", "start_at": then.isoformat()}
        for method in ("GET", "PUT", "POST"):
            assert (await client.request(method, url, json=plan)).status_code == 401
        assert not entered.is_set()
        response = await client.get(url, headers=headers)
        assert response.json()["job"]["next_run_at"] is None
        assert len(response.json()["ranking"]) == 30
        assert (await client.put(url, headers=headers, json={**plan, "start_at": "2020-01-01T01:00:00"})).status_code == 422
        assert (await client.put(url, headers=headers, json={**plan, "start_at": "2020-01-01T01:00:00Z"})).status_code == 422
        assert (await client.put(url, headers=headers, json=plan)).status_code == 200
        assert jobs.OpeningJobs(tmp_path).status().next_run_at == then
        assert not entered.is_set()
        assert (await client.post(url, headers=headers)).status_code == 202
        await asyncio.wait_for(entered.wait(), 1)
        assert (await client.post(url, headers=headers)).status_code == 409
        with pytest.raises(Timeout):
            jobs.OpeningJobs(tmp_path).start()
        assert scheduler.status().next_run_at == then
        assert (await client.put(url, headers=headers, json={"frequency": "off"})).status_code == 200
        finish.set()
        await scheduler.running
        state = (await client.get(url, headers=headers)).json()["job"]
        assert state["next_run_at"] is None and state["status"] == "succeeded"
        assert state["trigger"] == "manual" and state["last_success"]


@pytest.mark.asyncio
async def test_overdue_schedule_runs_once_after_restart_and_keeps_previous_success(tmp_path, monkeypatch):
    monkeypatch.setenv("ARENA_ADMIN_TOKEN", "a" * 32)
    monkeypatch.setenv("ARENA_LOCAL_ADMIN", "1")
    last = datetime.now(jobs.KST) - timedelta(days=1)
    scheduler = jobs.OpeningJobs(tmp_path)
    previous = jobs.CollectionState(schedule=jobs.Schedule(frequency="once", start_at=last), next_run_at=last,
                                    status="running", last_success=last, result={"count": 30})
    scheduler.path.write_text(previous.model_dump_json())
    assert scheduler.status().status == "interrupted"
    calls = []

    async def failed_collection():
        calls.append(1)
        raise RuntimeError("incomplete observations")

    monkeypatch.setattr(jobs, "collect_popular_openings", failed_collection)
    async with scheduler.lifespan():
        await asyncio.wait_for(scheduler.timer, 1)
        await scheduler.running
    async with jobs.OpeningJobs(tmp_path).lifespan():
        state = scheduler.status()
        assert calls == [1]
        assert state.trigger == "scheduled" and state.status == "failed"
        assert state.schedule.frequency == "off" and state.next_run_at is None
        assert state.last_success == last and state.result == {"count": 30}
