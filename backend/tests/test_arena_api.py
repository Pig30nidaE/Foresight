"""Run replay/worker integration with ARENA_TEST_DATABASE_URL pointing at test Postgres."""
import asyncio
import json
import os
from uuid import uuid4

import httpx
import pytest
import sqlalchemy as sa
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import create_async_engine

from app.features.arena import api, providers, store, worker


def arena_app():
    app = FastAPI()
    app.include_router(api.router)
    return app


def test_paid_creation_is_opt_in_and_origin_checked(monkeypatch):
    monkeypatch.delenv("ARENA_LOCAL_CONTROL", raising=False)
    monkeypatch.delenv("ARENA_OPERATOR_TOKEN", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    async def scenario():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=arena_app()), base_url="http://localhost:8000") as client:
            assert (await client.post("/matches", json={})).status_code == 403
            monkeypatch.setenv("ARENA_LOCAL_CONTROL", "1")
            assert (await client.post("/matches", headers={"Origin": "https://foreign.example"}, json={})).status_code == 403
            assert (await client.post("/matches", headers={"Host": "foreign.example"}, json={})).status_code == 403
            assert (await client.post("/matches", content="{}", headers={"content-type": "text/plain"})).status_code == 415
            assert (await client.post("/matches", json={})).status_code == 409  # missing provider key
            assert (await client.post("/matches", json={"moves": ["0000"]})).status_code == 422
            monkeypatch.setenv("ARENA_OPERATOR_TOKEN", "test-operator")
            assert (await client.post("/matches", json={})).status_code == 403
            assert (await client.post("/matches", json={}, headers={"Authorization": "Bearer test-operator"})).status_code == 409
    asyncio.run(scenario())


def test_popular_study_reports_unavailable_pool(monkeypatch, tmp_path):
    from app.features.arena import opening_pool

    monkeypatch.setenv("ARENA_LOCAL_CONTROL", "1")
    monkeypatch.delenv("ARENA_OPERATOR_TOKEN", raising=False)
    monkeypatch.setattr(opening_pool, "_SNAPSHOT", tmp_path / "missing.json")

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=arena_app()), base_url="http://localhost:8000") as client:
            response = await client.post("/studies", json={
                "white": "a", "black": "b", "mode": "paired",
                "opening_source": "popular_top30", "max_calls": 2})
            assert response.status_code == 503
            assert "opening pool unavailable" in response.json()["detail"]

    asyncio.run(scenario())


@pytest.mark.skipif(not os.getenv("ARENA_TEST_DATABASE_URL"), reason="requires a disposable PostgreSQL database")
def test_reconnect_is_read_only_and_restart_never_replays_paid_turn(monkeypatch):
    monkeypatch.setenv("ARENA_LOCAL_CONTROL", "1")
    monkeypatch.delenv("ARENA_OPERATOR_TOKEN", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "unit-test")
    calls = []
    async def request_move(model, prompt, summary, *, max_output_tokens, total_timeout):
        assert total_timeout is None
        calls.append(model)
        await summary("Public test summary.")
        return providers.ProviderResult("d8h4", 2, {}, model)
    monkeypatch.setattr(providers, "request_move", request_move)

    async def scenario():
        url = os.environ["ARENA_TEST_DATABASE_URL"]
        schema = "arena_test_" + uuid4().hex
        admin = create_async_engine(url)
        db = create_async_engine(url, connect_args={"server_settings": {"search_path": schema}})
        monkeypatch.setattr(api.session, "engine", db)
        try:
            async with admin.begin() as conn:
                await conn.execute(sa.schema.CreateSchema(schema))
            async with db.begin() as conn:
                for table in (store.matches, store.events):
                    await conn.run_sync(table.create)
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=arena_app()), base_url="http://localhost:8000") as client:
                created = await client.post("/matches", json={"moves": ["f2f3", "e7e5", "g2g4"], "max_calls": 2})
                assert created.status_code == 201, created.text
                path = "/matches/" + created.json()["id"]
                async with db.connect() as conn:
                    async with conn.begin():
                        row = await worker.claim(conn)
                    await worker.execute(conn, row.id, row.config)
                game = (await client.get(path)).json()
                events = game["events"]
                assert game["status"] == "completed" and events[-1]["data"]["result"] == "0-1"
                assert events[-1]["data"]["reason"] == "checkmate"
                assert events[-1]["data"]["clock_ms"]["white"] == 1_800_000
                assert 0 < events[-1]["data"]["clock_ms"]["black"] <= 1_800_000
                assert "adjudication" not in game["settings"]
                assert [e["data"]["stage"] for e in events if e["type"] == "review"] == ["preview", "final"]
                assert [e["data"]["san"] for e in events if e["type"] == "move"] == ["Qh4#"]
                assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
                response = await client.get(path + "/stream?after=1", headers={"Last-Event-ID": "2"})
                replay = [json.loads(s[6:]) for s in response.text.splitlines() if s.startswith("data: ")]
                assert replay == events[2:]
                assert (await client.get(path + f"/stream?after={len(events)}")).status_code == 204
                assert (await client.get(path + f"/stream?after={len(events) + 1}")).status_code == 400
                assert calls == ["gpt-6-luna"]

                study = await client.post("/studies", json={"white": "gpt-6.1-terra", "black": "gpt-6-luna",
                                    "openings": [{}], "mode": "position", "max_calls": 5})
                assert study.status_code == 201, study.text
                async with db.begin() as conn:
                    row = await worker.claim(conn)
                    await store.append(conn, row.id, "turn", 1, {"model": "gpt-6.1-terra", "attempt": 1})
                async with db.begin() as conn:
                    await worker.recover(conn)
                games = (await client.get("/studies/" + study.json()["id"])).json()["matches"]
                assert [g["white"] for g in games] == ["gpt-6.1-terra", "gpt-6-luna"]
                assert [g["max_calls"] for g in games] == [1, 1]
                assert [g["status"] for g in games] == ["interrupted", "queued"]
                assert games[0]["events"][-1]["data"]["reason"] == "worker_restart"
                assert calls == ["gpt-6-luna"]

                popular = await client.post("/studies", json={
                    "white": "gpt-6.1-terra", "black": "gpt-6-luna",
                    "mode": "paired", "opening_source": "popular_top30", "max_calls": 5})
                assert popular.status_code == 201, popular.text
                games = (await client.get("/studies/" + popular.json()["id"])).json()["matches"]
                assert [(g["white"], g["black"]) for g in games] == [
                    ("gpt-6.1-terra", "gpt-6-luna"), ("gpt-6-luna", "gpt-6.1-terra")]
                assert games[0]["start_fen"] == games[1]["start_fen"]
                assert all(g["settings"]["time_control"] == {"initial_ms": 1_800_000, "increment_ms": 0} for g in games)
                assert games[0]["moves"] == games[1]["moves"]
                assert games[0]["opening_draw"] == games[1]["opening_draw"]
                assert set(games[0]["opening_draw"]) == {"name", "eco", "games", "rank", "since", "until"}
                assert calls == ["gpt-6-luna"]
        finally:
            await db.dispose()
            async with admin.begin() as conn:
                await conn.execute(sa.schema.DropSchema(schema, cascade=True, if_exists=True))
            await admin.dispose()
    asyncio.run(scenario())
