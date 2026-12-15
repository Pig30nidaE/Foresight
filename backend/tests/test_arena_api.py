"""Run replay/worker integration with ARENA_TEST_DATABASE_URL pointing at test Postgres."""
import asyncio
import json
import os
from datetime import datetime, timezone
from uuid import UUID, uuid4

import httpx
import pytest
import sqlalchemy as sa
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import create_async_engine

from app.features.arena import api, providers, registry, store, worker


def arena_app():
    app = FastAPI()
    app.include_router(api.router)
    return app


def test_opening_heading_follows_named_positions_without_guessing_later_moves(monkeypatch):
    from app.shared.services import opening_db
    monkeypatch.setattr(opening_db, "_by_eco", {})
    monkeypatch.setattr(opening_db, "_by_epd", {})
    monkeypatch.setattr(opening_db, "_book_parent", {})
    opening_db._build_indexes([
        {"eco": "B20", "name": "Sicilian Defense", "pgn": "1. e4 c5", "uci": "", "epd": ""},
        {"eco": "B50", "name": "Sicilian Defense: Modern Variations", "pgn": "1. e4 c5 2. Nf3 d6", "uci": "", "epd": ""},
    ])
    board = api.chess.Board()
    for san in ("e4", "c5", "Nf3"):
        board.push_san(san)
    assert opening_db.get_entry_by_epd(board.epd()) is None
    assert opening_db.opening_label(board.fen(), starting_position=True) == {"eco": "B20", "name": "Sicilian Defense"}
    board.push_san("d6")
    assert opening_db.opening_label(board.fen())["eco"] == "B50"
    assert opening_db.opening_label("4k3/8/8/8/8/8/4P3/4K3 w - - 0 40", starting_position=True) is None


def test_paid_creation_is_opt_in_and_origin_checked(monkeypatch):
    monkeypatch.delenv("ARENA_LOCAL_CONTROL", raising=False)
    monkeypatch.delenv("ARENA_OPERATOR_TOKEN", raising=False)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    async def scenario():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=arena_app()), base_url="http://localhost:8000") as client:
            assert (await client.post("/matches", json={})).status_code == 403
            assert (await client.post("/seasons/verify", json={})).status_code == 403
            monkeypatch.setenv("ARENA_LOCAL_CONTROL", "1")
            assert (await client.post("/seasons/verify", headers={"Origin": "https://foreign.example"}, json={})).status_code == 403
            assert (await client.post("/matches", headers={"Origin": "https://foreign.example"}, json={})).status_code == 403
            assert (await client.post("/matches", headers={"Host": "foreign.example"}, json={})).status_code == 403
            assert (await client.post("/matches", content="{}", headers={"content-type": "text/plain"})).status_code == 415
            assert (await client.post("/matches", json={"moves": ["0000"]})).status_code == 422
            assert (await client.post("/matches", json={"benchmark": "blitz"})).status_code == 422
            assert (await client.post("/matches", json={"prompt_variant": "unknown"})).status_code == 422
            monkeypatch.setenv("ARENA_LOCAL_FRONTEND_PORT", "3001")
            for origin, expected in (("http://127.0.0.1:3001", 422), ("http://localhost:3000", 403),
                                     ("http://127.0.0.1.example:3001", 403)):
                assert (await client.post("/matches", headers={"Origin": origin},
                                          json={"moves": ["0000"]})).status_code == expected
            monkeypatch.setenv("ARENA_OPERATOR_TOKEN", "test-operator")
            assert (await client.post("/matches", json={})).status_code == 403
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
            single = await client.post("/matches", json={"opening_source": "popular_top30"})
            assert single.status_code == 503
            for manual in ({"moves": []}, {"start_fen": api.chess.STARTING_FEN}):
                conflict = await client.post("/matches", json={"opening_source": "popular_top30", **manual})
                assert conflict.status_code == 422

    asyncio.run(scenario())


@pytest.mark.skipif(not os.getenv("ARENA_TEST_DATABASE_URL"), reason="requires a disposable PostgreSQL database")
def test_reconnect_is_read_only_and_restart_never_replays_paid_turn(monkeypatch):
    monkeypatch.setenv("ARENA_LOCAL_CONTROL", "1")
    monkeypatch.delenv("ARENA_OPERATOR_TOKEN", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "unit-test")
    monkeypatch.setenv("ARENA_LOCAL_ADMIN", "1")
    monkeypatch.setenv("ARENA_ADMIN_TOKEN", "unit-test-console-token-for-arena")
    auth = {"Authorization": "Bearer unit-test-console-token-for-arena"}
    calls = []
    async def request_move(model, prompt, summary, *, total_timeout, configuration=None):
        assert total_timeout is None
        assert configuration == {"id": "gpt-6-luna", "provider": "openai",
                                 "api_model_id": "gpt-6-luna", "reasoning_effort": "medium"}
        calls.append(model)
        await summary("Public test summary.")
        return providers.ProviderResult("d8h4", 2, {"input_tokens": 240, "output_tokens": 61_000}, model)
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
                for table in (store.matches, store.events, registry.registry):
                    await conn.run_sync(table.create)
                await conn.execute(registry.registry.insert(), list(registry.DEFAULT_ROWS))
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=arena_app()), base_url="http://localhost:8000") as client:
                assert (await client.get("/matches")).json() == {"matches": [], "has_more": False}
                for query in ("limit=0", "limit=101", "offset=-1", "active=invalid"):
                    assert (await client.get("/matches?" + query)).status_code == 422
                from app.shared.services import opening_db
                monkeypatch.setattr(opening_db, "_by_epd", {})
                monkeypatch.setattr(opening_db, "_by_eco", {})
                monkeypatch.setattr(opening_db, "_book_parent", {})
                opening_db._build_indexes([
                    {"eco": "A02", "name": "Bird's Opening", "pgn": "1. f4", "epd": "", "uci": ""},
                    {"eco": "A00", "name": "Fool's Mate", "pgn": "1. f3 e5 2. g4 Qh4#", "epd": "", "uci": ""},
                ])
                created = await client.post("/matches", json={"moves": ["f2f3", "e7e5", "g2g4"], "max_calls": 2})
                assert created.status_code == 201, created.text
                path = "/matches/" + created.json()["id"]
                async with db.connect() as conn:
                    async with conn.begin():
                        await conn.execute(registry.registry.update().where(registry.registry.c.id == "gpt-6-luna")
                                           .values(active=False, reasoning_effort="high"))
                        row = await worker.claim(conn)
                    await worker.execute(conn, row.id, row.config)
                game = (await client.get(path)).json()
                events = game["events"]
                assert game["opening_positions"] == [None, None, None, None]
                assert next(e for e in events if e["type"] == "move")["opening"]["name"] == "Fool's Mate"
                assert game["status"] == "completed" and events[-1]["data"]["result"] == "0-1"
                assert events[-1]["data"]["reason"] == "checkmate"
                assert events[-1]["data"]["clock_ms"]["white"] == 1_800_000
                assert 0 < events[-1]["data"]["clock_ms"]["black"] <= 1_800_000
                assert "adjudication" not in game["settings"]
                attempt = next(e["data"] for e in events if e["type"] == "attempt")
                assert attempt["usage"]["output_tokens"] == 61_000
                assert attempt["usage"]["output_tokens"] > game["settings"]["token_reference"]["output_tokens"]
                assert [e["data"]["stage"] for e in events if e["type"] == "review"] == ["preview", "final"]
                assert [e["data"]["san"] for e in events if e["type"] == "move"] == ["Qh4#"]
                assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
                response = await client.get(path + "/stream?after=1", headers={"Last-Event-ID": "2"})
                replay = [json.loads(s[6:]) for s in response.text.splitlines() if s.startswith("data: ")]
                assert replay == events[2:]
                assert (await client.get(path + f"/stream?after={len(events)}")).status_code == 204
                assert (await client.get(path + f"/stream?after={len(events) + 1}")).status_code == 400
                assert calls == ["gpt-6-luna"]

                async with db.begin() as conn:
                    await conn.execute(registry.registry.update().where(registry.registry.c.id == "gpt-6-luna")
                                       .values(active=True, reasoning_effort="medium"))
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
                assert [g["max_calls"] for g in games] == [2, 2]
                assert all(g["settings"]["position_only"] for g in games)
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
                assert [(g["model_settings"]["white"]["id"], g["model_settings"]["black"]["id"]) for g in games] == [
                    ("gpt-6.1-terra", "gpt-6-luna"), ("gpt-6-luna", "gpt-6.1-terra")]
                assert games[0]["start_fen"] == games[1]["start_fen"]
                assert all(g["settings"]["time_control"] == {"initial_ms": 1_800_000, "increment_ms": 0} for g in games)
                assert games[0]["moves"] == games[1]["moves"]
                assert games[0]["opening_draw"] == games[1]["opening_draw"]
                assert games[0]["opening_draw"]["line"]["name"]
                assert calls == ["gpt-6-luna"]

                strength = await client.post("/studies", json={
                    "white": "gpt-6.1-terra", "black": "gpt-6-luna", "benchmark": "strength",
                    "mode": "position", "openings": [{"moves": ["e2e4"]}], "max_calls": 1,
                    "prompt_variants": ["baseline", "uci", "mixed", "san", "visual"]})
                assert strength.status_code == 201
                comparison = (await client.get("/studies/" + strength.json()["id"])).json()
                assert set(comparison["stats"]["variants"]) == {"baseline", "uci", "mixed", "san", "visual"}
                assert len(comparison["matches"]) == 10
                for g in comparison["matches"]:
                    assert g["settings"]["benchmark"] == "strength" and g["settings"]["time_control"] is None
                    assert g["max_calls"] == 1 and g["moves"] == ["e2e4"]
                unclocked = await client.post("/matches", json={"benchmark": "strength", "prompt_variant": "san"})
                snapshot = (await client.get("/matches/" + unclocked.json()["id"])).json()
                assert snapshot["start_fen"] == api.chess.STARTING_FEN
                assert snapshot["opening_draw"]["line"]["eco"] and snapshot["moves"]
                assert snapshot["events"] == []
                assert snapshot["settings"]["time_control"] is None
                assert snapshot["settings"]["benchmark"] == "strength"
                rows = (await client.get("/matches?active=true")).json()["matches"]
                listed = next(m for m in rows if m["id"] == snapshot["id"])
                assert listed["benchmark"] == "strength"
                assert listed["prompt_variant"] == snapshot["settings"]["prompt_variant"] == "san"
                assert calls == ["gpt-6-luna"]

                assert listed["public_analysis"] is False
                monkeypatch.setenv("BAZE_API_KEY", "unit-test")
                async with db.begin() as conn:
                    await conn.execute(registry.registry.insert().values(
                        id="gateway", provider="baze", api_model_id="kimi-k3", active=True, reasoning_effort="medium"))
                for mode in ("paired", "position"):
                    response = await client.post("/studies", json={
                        "white": "gateway", "black": "gpt-6-luna", "mode": mode,
                        "openings": [{}], "max_calls": 1, "prompt_variants": ["mixed"]})
                    games = (await client.get("/studies/" + response.json()["id"])).json()["matches"]
                    assert [g["white"] for g in games] == ["gateway", "gpt-6-luna"]
                    assert all(g["settings"]["public_analysis"] and g["settings"]["prompt_variant"] == "mixed"
                               for g in games)
                listed = (await client.get("/matches?active=true")).json()["matches"]
                assert all(next(m for m in listed if m["id"] == g["id"])["public_analysis"] for g in games)

                # A season is one atomic queue submission, not a comparison study.
                monkeypatch.setenv("ARENA_MATCH_CONCURRENCY", "2")
                roster = ["claude-sonnet-5-5", "claude-opus-5-5", "gpt-6.1-terra", "gpt-6.2-sol",
                          "gemini-3.8-flash", "gemini-4-hydrogen"]
                body = {"models": roster, "name": "League", "concurrency": 2, "max_calls": 12,
                        "legs": 2, "benchmark": "strength", "engine": False}
                monkeypatch.setenv("ANTHROPIC_API_KEY", "unit-test")
                monkeypatch.setenv("GEMINI_API_KEY", "unit-test")
                assert (await client.post("/seasons", json=body)).status_code == 409
                async with db.begin() as conn:
                    await conn.execute(registry.registry.update().where(registry.registry.c.id.in_(roster)).values(active=True))
                    await conn.execute(registry.registry.insert().values(
                        id="second-sonnet", provider="baze", api_model_id=roster[0], active=True, reasoning_effort="medium"))
                seats = (await client.get("/config")).json()["season_roster"]
                assert [s["api_model_id"] for s in seats] == roster
                assert seats[0]["ids"] == [roster[0], "second-sonnet"]
                for changes in ({"models": roster[:-1]}, {"concurrency": 3}, {"models": roster[:-1] + ["unknown"]},
                                {"models": roster[:-1] + ["second-sonnet"]}):
                    assert (await client.post("/seasons", json=body | changes)).status_code == 422
                assert (await client.get("/seasons")).json()["seasons"] == []
                created = await client.post("/seasons", json=body)
                assert created.status_code == 201, created.text
                key = created.json()["id"]
                assert (await client.get("/studies/" + key)).status_code == 404
                assert (await client.get("/seasons")).json()["seasons"][0]["queued"] == 30
                season_detail = (await client.get("/seasons/" + key)).json()
                assert season_detail["engine"] is False
                fixtures = season_detail["matches"]
                assert len(fixtures) == 30 and all("events" not in game for game in fixtures)
                first = (await client.get("/matches/" + fixtures[0]["id"])).json()
                assert first["season"]["id"] == key and first["season"]["round"] == 1
                assert first["settings"]["review"] is None and first["settings"]["time_control"] is None
                assert first["opening_draw"]["line"] == fixtures[0]["opening"] and first["moves"]
                assert first["model_settings"]["white"]["id"] == fixtures[0]["white"]
                cancel = "/seasons/" + key + "/cancel"
                monkeypatch.setenv("ARENA_LOCAL_CONTROL", "0")
                assert (await client.post(cancel, json={})).status_code == 403
                assert (await client.post("/seasons", json=body)).status_code == 403
                monkeypatch.setenv("ARENA_LOCAL_CONTROL", "1")
                assert (await client.post(cancel, json={})).json() == {"cancelled": 30}
                assert (await client.post(cancel, json={})).json() == {"cancelled": 0}
                stopped = (await client.get("/matches/" + fixtures[0]["id"])).json()
                assert [e["data"]["reason"] for e in stopped["events"]] == ["operator_cancelled"]

                async with db.begin() as conn:
                    await store.cancel_active(conn, store.matches.c.status == "queued")
                monkeypatch.setenv("ARENA_MATCH_CONCURRENCY", "3")
                six = ["second-sonnet", *roster[1:]]
                league = await client.post("/seasons", json=body | {"models": six, "legs": 1, "concurrency": 3})
                assert league.status_code == 201
                async with db.begin() as conn:
                    games = [(await worker.claim(conn)).config for _ in range(3)]
                    assert all(g["season"]["round"] == 1 for g in games)
                    assert {g[color] for g in games for color in ("white", "black")} == set(six)
                    assert await worker.claim(conn) is None
                path = "/seasons/" + league.json()["id"]
                assert (await client.post(path + "/cancel", json={})).json() == {"cancelled": 15}

                # A smaller explicit window still limits the number of overlapping rounds.
                monkeypatch.delenv("ARENA_MATCH_CONCURRENCY")
                league = await client.post("/seasons", json={"name": "Six boards", "models": six,
                                                              "max_calls": 4, "concurrency": 6})
                assert league.status_code == 201, league.text
                path = "/seasons/" + league.json()["id"]
                async with db.begin() as conn:
                    boards = [await worker.claim(conn) for _ in range(6)]
                    assert [b.config["season"]["round"] for b in boards] == [1, 1, 1, 2, 2, 2]
                    assert all(b.config["settings"]["review"]["engine"] == "Stockfish 18" for b in boards)
                    assert await worker.claim(conn) is None
                state = (await client.get(path)).json()
                assert state["concurrency"] == 6 and state["engine"] is True
                assert sum(g["status"] == "running" for g in state["matches"]) == 6
                async with db.begin() as conn:
                    await store.cancel_match(conn, boards[3].id)
                    assert await worker.claim(conn) is None
                    for board in boards[:3]:
                        await store.cancel_match(conn, board.id)
                    assert (await worker.claim(conn)).config["season"]["round"] == 3
                assert (await client.post(path + "/cancel", json={})).json() == {"cancelled": 11}

                chosen = [*roster[:-1], "gpt-6-luna"]
                levels = {chosen[0]: "high", chosen[-1]: "low"}
                selection = {"models": chosen, "reasoning_efforts": levels}
                original = (await client.get("/config")).json()["models"]
                for legs, total in ((1, 15), (2, 30)):
                    league = await client.post("/seasons", json=selection | {"name": "Open", "max_calls": 4, "legs": legs})
                    assert league.status_code == 201, league.text
                    path = "/seasons/" + league.json()["id"]
                    async with db.begin() as conn:
                        games = [(await worker.claim(conn)).config for _ in range(total)]
                        assert await worker.claim(conn) is None
                    for game in games:
                        for model in game["model_settings"].values():
                            assert model["id"] in chosen
                            assert model["reasoning_effort"] == levels.get(model["id"], "medium")
                    state = (await client.get(path)).json()
                    assert state["concurrency"] == total
                    assert all(row["status"] == "running" for row in state["matches"])
                    assert {r["model"]: r["reasoning_effort"] for r in state["standings"]} == {
                        key: levels.get(key, "medium") for key in chosen}
                    assert (await client.post(path + "/cancel", json={})).json() == {"cancelled": total}

                checks = []
                async def probe(model, prompt, summary, *, configuration, total_timeout):
                    checks.append((model, configuration["reasoning_effort"]))
                    await summary("not exposed")
                    if model == chosen[0]:
                        raise providers.ProviderInterrupted("provider_auth")
                    if model == chosen[1]:
                        return providers.ProviderResult("illegal response", 2, {}, model)
                    if model == chosen[2]:
                        raise TimeoutError
                    return providers.ProviderResult("e2e4", 2, {}, model)

                before = (await client.get("/matches")).json()
                with monkeypatch.context() as patch:
                    patch.setattr(providers, "request_move", probe)
                    for invalid in ({"models": []}, {"models": [chosen[0], "second-sonnet"]},
                                    {"models": ["unknown"]}, {"models": ["gateway"], "reasoning_efforts": {"gateway": "high"}}):
                        assert (await client.post("/seasons/verify", json=invalid)).status_code == 422
                    assert not checks
                    verified = await client.post("/seasons/verify", json=selection)
                assert verified.status_code == 200 and "not exposed" not in verified.text
                assert sorted(checks) == sorted((key, levels.get(key, "medium")) for key in chosen)
                assert [r["error"] for r in verified.json()] == ["provider_auth", "format", "provider_timeout", None, None, None]
                assert [r["move"] for r in verified.json()] == [None] * 3 + ["e2e4"] * 3
                assert (await client.get("/matches")).json() == before
                assert (await client.get("/config")).json()["models"] == original

                # Isolate deterministic, tied timestamps and multiple finished events.
                ids = [UUID(int=i) for i in (1, 2, 3, 4)]
                timestamp = datetime(2024, 1, 1, tzinfo=timezone.utc)
                time_control = {"initial_ms": 60000, "increment_ms": 1000}
                async with db.begin() as conn:
                    await conn.execute(store.events.delete())
                    await conn.execute(store.matches.delete())
                    await conn.execute(store.matches.insert(), [
                        {"id": key, "created_at": timestamp, "status": status, "last_seq": 0,
                         "mode": "paired" if status == "completed" else None,
                         "config": {"white": "white-model", "black": "black-model",
                                    "settings": {"time_control": time_control}, "secret": "not public"}}
                        for key, status in zip(ids, ("queued", "running", "completed", "interrupted"))
                    ])
                    await conn.execute(store.events.insert(), [
                        {"match_id": ids[2], "seq": 1, "type": "finished", "ply": 0,
                         "data": {"result": "1-0", "secret": "not public"}},
                        {"match_id": ids[2], "seq": 2, "type": "finished", "ply": 0,
                         "data": {"result": "0-1", "secret": "not public"}},
                    ])
                first = (await client.get("/matches?limit=2")).json()
                second = (await client.get("/matches?limit=2&offset=2")).json()
                assert first["has_more"] is True and second["has_more"] is False
                assert [m["id"] for m in first["matches"] + second["matches"]] == [
                    str(key) for key in reversed(ids)]
                completed = first["matches"][1]
                assert completed == {
                    "id": str(ids[2]), "white": "white-model", "black": "black-model",
                    "status": "completed", "created_at": timestamp.isoformat(), "result": "0-1",
                    "mode": "paired", "time_control": time_control,
                }
                assert all(m["result"] is None for m in first["matches"][:1] + second["matches"])
                active = (await client.get("/matches?active=true")).json()
                assert [m["status"] for m in active["matches"]] == ["running", "queued"]
                assert active["has_more"] is False
                assert (await client.get("/matches?offset=4")).json() == {"matches": [], "has_more": False}

                console = "/admin/matches"
                stop = f"{console}/{ids[0]}/cancel"
                assert (await client.get(console)).status_code == 401
                assert (await client.post(stop)).status_code == 401
                assert (await client.get(f"{console}?status=invalid", headers=auth)).status_code == 422
                queued = await client.get(f"{console}?status=queued", headers=auth)
                assert [m["id"] for m in queued.json()["matches"]] == [str(ids[0])]
                assert (await client.post(f"{console}/{uuid4()}/cancel", headers=auth)).status_code == 404
                cancelled = await client.post(stop, headers=auth)
                assert cancelled.status_code == 200 and cancelled.json() == {"status": "interrupted"}
                assert (await client.post(stop, headers=auth)).status_code == 409
                assert (await client.post(f"{console}/{ids[2]}/cancel", headers=auth)).status_code == 409
                ended = await client.get(f"{console}?status=interrupted", headers=auth)
                assert [(m["id"], m.get("reason")) for m in ended.json()["matches"]] == [
                    (str(ids[3]), None), (str(ids[0]), "operator_cancelled"),
                ]
                streamed = await client.get(f"/matches/{ids[0]}/stream")
                replayed = (await client.get(f"/matches/{ids[0]}")).json()
                assert [json.loads(line[6:]) for line in streamed.text.splitlines() if line.startswith("data: ")] == replayed["events"]
                assert [(ev["type"], ev["data"]["reason"]) for ev in replayed["events"]] == [
                    ("finished", "operator_cancelled"),
                ]
        finally:
            await db.dispose()
            async with admin.begin() as conn:
                await conn.execute(sa.schema.DropSchema(schema, cascade=True, if_exists=True))
            await admin.dispose()
    asyncio.run(scenario())
