"""Management integration uses an isolated schema in ARENA_TEST_DATABASE_URL."""
import asyncio
import os
from uuid import uuid4

import httpx
import pytest
import sqlalchemy as sa
from pydantic import ValidationError
from fastapi import FastAPI
from sqlalchemy.ext.asyncio import create_async_engine

from app.features.arena import api, management, registry, store

TOKEN = "a" * 32
HEADERS = {"Authorization": "Bearer " + TOKEN}


def app():
    result = FastAPI()
    result.include_router(api.router)
    return result


def test_admin_disabled_and_authorization(monkeypatch):
    async def scenario():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app()), base_url="http://localhost") as client:
            monkeypatch.delenv("ARENA_LOCAL_ADMIN", raising=False)
            monkeypatch.setenv("ARENA_ADMIN_TOKEN", TOKEN)
            assert (await client.get("/admin/schedules", headers=HEADERS)).status_code == 404
            monkeypatch.setenv("ARENA_LOCAL_ADMIN", "1")
            monkeypatch.setenv("ARENA_ADMIN_TOKEN", "short")
            assert (await client.get("/admin/schedules", headers=HEADERS)).status_code == 404
            monkeypatch.setenv("ARENA_ADMIN_TOKEN", TOKEN)
            for header in ({}, {"Authorization": "bearer " + TOKEN}, {"Authorization": "Bearer " + TOKEN + "x"}):
                assert (await client.get("/admin/schedules", headers=header)).status_code == 401
    asyncio.run(scenario())


def test_admin_provider_choices_are_authorized_and_follow_worker_routing(monkeypatch):
    monkeypatch.setenv("ARENA_LOCAL_ADMIN", "1")
    monkeypatch.setenv("ARENA_ADMIN_TOKEN", TOKEN)
    monkeypatch.setenv("OPENAI_API_KEY", "direct-key-must-not-leak")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "claude-key-must-not-leak")
    monkeypatch.setenv("GROQ_API_KEY", " ")
    monkeypatch.delenv("BAZE_API_KEY", raising=False)

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app()), base_url="http://localhost") as client:
            assert (await client.get("/admin/providers")).status_code == 401
            response = await client.get("/admin/providers", headers=HEADERS)
            assert response.status_code == 200 and response.headers["cache-control"] == "no-store"
            assert "direct-key-must-not-leak" not in response.text
            assert "claude-key-must-not-leak" not in response.text
            sources = {item["id"]: item for item in response.json()["providers"]}
            assert sources["openai"]["key_configured"] is True
            assert sources["openai"]["discovery"] is True
            assert sources["anthropic"]["label"] == "Anthropic (Claude API)"
            assert sources["anthropic"]["key_configured"] and sources["anthropic"]["discovery"]
            assert sources["groq"]["key_configured"] is False
            assert sources["baze"]["key_configured"] is False
            assert sources["baze"]["discovery"] is True
            assert all("models" not in source and source["docs_url"].startswith("https://") for source in sources.values())
            monkeypatch.setenv("BAZE_API_KEY", "baze-key-must-not-leak")
            response = await client.get("/admin/providers", headers=HEADERS)
            assert "baze-key-must-not-leak" not in response.text
            assert next(item for item in response.json()["providers"] if item["id"] == "baze")["key_configured"] is True

    asyncio.run(scenario())


def test_vertex_provider_status_requires_a_project_and_does_not_expose_credentials(monkeypatch):
    monkeypatch.setenv("ARENA_LOCAL_ADMIN", "1")
    monkeypatch.setenv("ARENA_ADMIN_TOKEN", TOKEN)
    monkeypatch.setenv("VERTEX_AI_API_KEY", "vertex-key-must-not-leak")
    monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)
    monkeypatch.delenv("GOOGLE_CLOUD_LOCATION", raising=False)

    async def scenario():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app()), base_url="http://localhost") as client:
            async def vertex_info():
                response = await client.get("/admin/providers", headers=HEADERS)
                assert response.status_code == 200
                assert "vertex-key-must-not-leak" not in response.text
                return next(item for item in response.json()["providers"] if item["id"] == "vertex")

            assert not (await vertex_info())["key_configured"]
            monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-billing-project")
            info = await vertex_info()
            assert info["key_configured"] and not info["discovery"]
            response = await client.get("/admin/providers/vertex/models", headers=HEADERS)
            assert response.status_code == 409

    asyncio.run(scenario())


@pytest.mark.parametrize("provider,api_model_id", [
    ("vertex", "gemini-3.8-flash"),
    ("groq", "openai/gpt-oss-120b"),
    ("alibaba", "qwen3.8-max"),
    ("nvidia", "nvidia/nemotron-3-ultra-550b-a55b"),
    ("vercel", "nvidia/nemotron-3.5-lightning-free"),
    ("cerebras", "qwen-3.8-27b"),
    ("lg", "k-exaone"),
])
def test_provider_registration_validation(provider, api_model_id):
    data = {"provider": provider, "api_model_id": api_model_id,
            "reasoning_effort": "medium", "active": False}
    assert registry.ModelRegistrationInput(**data).api_model_id == api_model_id
    for changes in ({"id": "bad/id"}, {"api_model_id": "/bad"}, {"api_model_id": "bad/"},
                    {"api_model_id": "a/b/c"}, {"api_model_id": "a/../b"},
                    {"api_model_id": "a" * 101}, {"api_model_id": "https://example.com"}):
        with pytest.raises(ValidationError):
            registry.ModelRegistrationInput(**{**data, **changes})


def test_generated_model_ids_are_stable_bounded_and_collision_resistant():
    assert registry.model_id("baze", "claude-sonnet-5-5") == "baze-claude-sonnet-5-5"
    assert registry.model_id("openai", "gpt-6.2-sol") == "openai-gpt-6.2-sol"
    first = registry.model_id("groq", "a/b")
    assert first == registry.model_id("groq", "a/b")
    assert first != registry.model_id("groq", "a-b")
    assert first != registry.model_id("vercel", "a/b")
    assert len(registry.model_id("anthropic", "a" * 100)) <= 100


@pytest.mark.parametrize("native", ["deepseek-v4.1-flash", "gemini-4-carbon", "qwen3.8-max", "google/gemma-4-31B-it"])
def test_baze_accepts_text_models_with_canonical_ids(native):
    item = registry.ModelRegistrationInput(provider="baze", api_model_id=native,
                                           reasoning_effort="medium", active=True)
    assert item.api_model_id == native
    for unsafe in ("../" + native, "https://example.com", "provider/a/b"):
        with pytest.raises(ValidationError):
            registry.ModelRegistrationInput(provider="baze", api_model_id=unsafe,
                                            reasoning_effort="medium", active=True)


@pytest.mark.parametrize("provider", ["openai", "anthropic", "google", "vertex", "alibaba", "cerebras", "lg"])
def test_non_namespaced_provider_rejects_slash(provider):
    with pytest.raises(ValidationError):
        registry.ModelRegistrationInput(provider=provider, api_model_id="models/gemini",
                                   reasoning_effort="medium", active=False)


@pytest.mark.asyncio
async def test_invalid_text_and_timezone_bounds_rejected_before_touching_arena_storage(monkeypatch):
    monkeypatch.setenv("ARENA_LOCAL_ADMIN", "1")
    monkeypatch.setenv("ARENA_ADMIN_TOKEN", TOKEN)
    monkeypatch.setenv("ARENA_LOCAL_CONTROL", "1")
    monkeypatch.delenv("ARENA_OPERATOR_TOKEN", raising=False)
    monkeypatch.setattr(api.session, "engine", None)
    bad = "name\0suffix"
    profile = {"display_name": "name", "company": "company", "released": None, "description": "", "traits": []}
    schedule = {"white": "a", "black": "b", "scheduled_at": "2026-12-12T03:00:00Z", "status": "draft", "note": ""}
    rules = {"title": "Rules", "description": "", "sections": [
        {"id": key, "title": "Section", "paragraphs": ["Game"]} for key in management.SECTION_IDS
    ]}
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app()), base_url="http://localhost", headers=HEADERS) as client:
        for change in ({"note": bad}, {"white": bad}, {"black": bad}, {"scheduled_at": "0001-01-01T00:00:00+09:00"},
                       {"scheduled_at": "9999-12-31T23:59:59-01:00"}):
            assert (await client.post("/admin/schedules", json={**schedule, **change})).status_code == 422
        for change in ({"description": bad}, {"traits": [bad]}, {"display_name": bad}):
            assert (await client.put("/admin/models/demo", json={**profile, **change})).status_code == 422
        for suffix, body in (("", profile), ("/activation", {"active": False}), ("/runtime", {"reasoning_effort": "low"})):
            assert (await client.put("/admin/models/a%00b" + suffix, json=body)).status_code == 422
        rules["sections"][2]["paragraphs"].append(bad)
        assert (await client.put("/admin/rules", json=rules)).status_code == 422
        assert (await client.post("/matches", json={"white": bad, "moves": []})).status_code == 422
        study = {"white": "a", "black": bad, "mode": "paired", "openings": [{}], "max_calls": 2}
        assert (await client.post("/studies", json=study)).status_code == 422


@pytest.mark.skipif(not os.getenv("ARENA_TEST_DATABASE_URL"), reason="requires a disposable PostgreSQL database")
def test_content_and_manual_schedule_persistence(monkeypatch):
    monkeypatch.setenv("ARENA_LOCAL_ADMIN", "1")
    monkeypatch.setenv("ARENA_ADMIN_TOKEN", TOKEN)
    monkeypatch.setenv("ARENA_LOCAL_CONTROL", "1")
    monkeypatch.delenv("ARENA_OPERATOR_TOKEN", raising=False)
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-anthropic")
    for env in ("GROQ_API_KEY", "DASHSCOPE_API_KEY", "NVIDIA_API_KEY",
                "AI_GATEWAY_API_KEY", "CEREBRAS_API_KEY", "EXAONE_API_KEY"):
        monkeypatch.delenv(env, raising=False)
    async def scenario():
        url = os.environ["ARENA_TEST_DATABASE_URL"]
        schema = "arena_management_test_" + uuid4().hex
        admin = create_async_engine(url)
        db = create_async_engine(url, connect_args={"server_settings": {"search_path": schema}})
        monkeypatch.setattr(api.session, "engine", db)
        try:
            async with admin.begin() as conn:
                await conn.execute(sa.schema.CreateSchema(schema))
            async with db.begin() as conn:
                for table in (store.matches, store.events, registry.registry, management.profiles, management.rules, management.schedules):
                    await conn.run_sync(table.create)
                await conn.execute(registry.registry.insert(), list(registry.DEFAULT_ROWS))
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app()), base_url="http://localhost") as client:
                for path in ("/matches", "/admin/matches", "/schedules", "/admin/schedules"):
                    for offset in (-1, 2**31, 2**64):
                        assert (await client.get(path, params={"offset": offset}, headers=HEADERS)).status_code == 422
                    end = await client.get(path, params={"offset": 2**31 - 1}, headers=HEADERS)
                    assert end.status_code == 200 and not end.json()["has_more"]
                defaults = (await client.get("/models")).json()["models"]
                model = defaults[0]
                assert len(defaults) == 20 and model["enabled"]
                seeded = {item["id"]: item for item in defaults}
                for identity, provider, native, effort in (
                    ("qwen3.8-max", "alibaba", "qwen3.8-max", "medium"),
                    ("groq-gpt-oss-120b", "groq", "openai/gpt-oss-120b", "medium"),
                    ("nemotron-3-ultra", "nvidia", "nvidia/nemotron-3-ultra-550b-a55b", "medium"),
                    ("vercel-nemotron-3.5-lightning-free", "vercel", "nvidia/nemotron-3.5-lightning-free", "low"),
                    ("cerebras-qwen-3.8-27b", "cerebras", "qwen-3.8-27b", "medium"),
                    ("k-exaone", "lg", "k-exaone", "low"),
                ):
                    assert seeded[identity]["provider"] == provider and seeded[identity]["api_model_id"] == native
                    assert seeded[identity]["reasoning_effort"] == effort
                    assert not seeded[identity]["active"] and not seeded[identity]["enabled"]
                assert defaults[1]["active"] and defaults[1]["enabled"]
                monkeypatch.delenv("OPENAI_API_KEY")
                assert (await client.post("/matches", json={"white": model["id"], "black": model["id"]})).status_code == 409
                monkeypatch.setenv("OPENAI_API_KEY", "test-openai")
                assert (await client.post("/matches", json={"white": "unknown", "black": model["id"]})).status_code == 422
                registration = {"provider": "anthropic", "api_model_id": "claude-native",
                                "reasoning_effort": "high", "active": True}
                created_model = await client.post("/admin/models", json=registration, headers=HEADERS)
                assert created_model.status_code == 201
                assert created_model.json()["active"] and created_model.json()["enabled"]
                claude_id = created_model.json()["id"]
                assert created_model.json()["company"] == "Anthropic"
                assert (await client.post("/admin/models", json=registration, headers=HEADERS)).status_code == 409
                assert (await client.post("/admin/models", json={**registration, "id": "../bad"}, headers=HEADERS)).status_code == 422
                assert (await client.post("/admin/models", json={**registration, "provider": "google", "api_model_id": "models/gemini"}, headers=HEADERS)).status_code == 422
                assert (await client.put(f"/admin/models/{claude_id}/runtime", json={**registration}, headers=HEADERS)).status_code == 422
                assert (await client.get("/config")).json()["models"][-1]["enabled"]
                study = await client.post("/studies", json={"white": claude_id, "black": model["id"],
                    "openings": [{}], "mode": "paired", "max_calls": 2})
                assert study.status_code == 201, study.text
                games = (await client.get("/studies/" + study.json()["id"])).json()["matches"]
                expected_match_ids = {game["id"] for game in games}
                assert [(g["model_settings"]["white"]["id"], g["model_settings"]["black"]["id"]) for g in games] == [
                    (claude_id, model["id"]), (model["id"], claude_id)]
                assert games[0]["model_settings"]["white"] == {"id": claude_id, "provider": "anthropic",
                    "api_model_id": "claude-native", "reasoning_effort": "high"}
                activation = f"/admin/models/{claude_id}/activation"
                assert (await client.put(activation, json={"active": False})).status_code == 401
                switched_off = await client.put(activation, json={"active": False}, headers=HEADERS)
                assert switched_off.status_code == 200 and not switched_off.json()["active"]
                assert switched_off.json()["reasoning_effort"] == "high"
                runtime = await client.put(f"/admin/models/{claude_id}/runtime", json={"reasoning_effort": "low"}, headers=HEADERS)
                assert runtime.status_code == 200 and not runtime.json()["enabled"]
                assert not next(item for item in (await client.get("/config")).json()["models"] if item["id"] == claude_id)["enabled"]
                assert (await client.post("/matches", json={"white": claude_id, "black": model["id"]})).status_code == 409
                assert (await client.get("/studies/" + study.json()["id"])).json()["matches"][0]["model_settings"] == games[0]["model_settings"]
                assert (await client.put("/admin/models/missing/runtime", json={"active": True, "reasoning_effort": "low"}, headers=HEADERS)).status_code == 404
                dynamic_schedule = {"white": claude_id, "black": model["id"],
                    "scheduled_at": "2026-12-12T12:00:00Z", "status": "draft", "note": ""}
                assert (await client.post("/admin/schedules", json=dynamic_schedule, headers=HEADERS)).status_code == 201
                profile = {"display_name": "테스트 모델", "company": "테스트", "description": "설명", "traits": ["특성"], "released": "2026-01-02"}
                assert (await client.put(f"/admin/models/{claude_id}", json=profile, headers=HEADERS)).status_code == 200
                assert (await client.get("/models")).json()["models"][-1]["display_name"] == profile["display_name"]
                with monkeypatch.context() as missing_key:
                    missing_key.delenv("ANTHROPIC_API_KEY")
                    assert (await client.put(activation, json={"active": True}, headers=HEADERS)).status_code == 409
                    assert not next(item for item in (await client.get("/config")).json()["models"] if item["id"] == claude_id)["active"]
                activated = await client.put(activation, json={"active": True}, headers=HEADERS)
                assert activated.status_code == 200 and activated.json()["enabled"] and activated.json()["reasoning_effort"] == "low"
                assert next(item for item in (await client.get("/config")).json()["models"] if item["id"] == claude_id)["enabled"]
                assert activated.json()["display_name"] == profile["display_name"]
                assert (await client.get("/studies/" + study.json()["id"])).json()["matches"][0]["model_settings"] == games[0]["model_settings"]
                for provider, native, key, company in (
                    ("groq", "openai/gpt-oss-120b", "GROQ_API_KEY", "Groq"),
                    ("alibaba", "qwen3.8-max", "DASHSCOPE_API_KEY", "Alibaba"),
                    ("nvidia", "nvidia/nemotron-3-ultra-550b-a55b", "NVIDIA_API_KEY", "NVIDIA"),
                    ("vercel", "nvidia/nemotron-3.5-lightning-free", "AI_GATEWAY_API_KEY", "Vercel AI Gateway"),
                    ("cerebras", "qwen-3.8-27b", "CEREBRAS_API_KEY", "Cerebras"),
                    ("lg", "k-exaone", "EXAONE_API_KEY", "LG AI Research"),
                ):
                    identity = next(item["id"] for item in defaults if item["provider"] == provider and item["api_model_id"] == native)
                    value = {"provider": provider, "api_model_id": native,
                             "reasoning_effort": "medium", "active": True}
                    if provider in ("vercel", "cerebras"):
                        assert (await client.post("/admin/models", json=value)).status_code == 401
                    assert (await client.post("/admin/models", json=value, headers=HEADERS)).status_code == 409
                    response = await client.put(f"/admin/models/{identity}/runtime",
                                                json={"active": True, "reasoning_effort": "medium"}, headers=HEADERS)
                    assert response.json()["company"] == company and not response.json()["enabled"]
                    assert key in response.json()["reason"]
                    monkeypatch.setenv(key, "test-key")
                    item = next(item for item in (await client.get("/models")).json()["models"] if item["id"] == identity)
                    assert item["enabled"]
                    match_id = None
                    if provider in ("vercel", "cerebras", "lg"):
                        sides = {"white": identity, "black": model["id"]} if provider == "vercel" else {"white": model["id"], "black": identity}
                        match = await client.post("/matches", json=sides)
                        assert match.status_code == 201
                        match_id = match.json()["id"]
                        expected_match_ids.add(match_id)
                        snapshot = (await client.get("/matches/" + match_id)).json()["model_settings"]
                        side = "white" if provider == "vercel" else "black"
                        assert snapshot[side] == {"id": identity, "provider": provider,
                                                  "api_model_id": native, "reasoning_effort": "medium"}
                    assert (await client.put(f"/admin/models/{identity}/runtime", json={**value, "api_model_id": "other"}, headers=HEADERS)).status_code == 422
                    updated = await client.put(f"/admin/models/{identity}/runtime",
                                               json={"active": False, "reasoning_effort": "high"}, headers=HEADERS)
                    assert updated.status_code == 200 and not updated.json()["enabled"]
                    assert updated.json()["provider"] == provider and updated.json()["api_model_id"] == native
                    assert (await client.post("/matches", json={"white": identity, "black": model["id"]})).status_code == 409
                    if match_id:
                        assert (await client.get("/matches/" + match_id)).json()["model_settings"] == snapshot
                qwen = await client.put("/admin/models/qwen3.8-max/runtime",
                                        json={"active": True, "reasoning_effort": "medium"}, headers=HEADERS)
                assert qwen.status_code == 200 and qwen.json()["enabled"]
                monkeypatch.setenv("VERTEX_AI_API_KEY", "test-vertex")
                monkeypatch.delenv("GOOGLE_CLOUD_PROJECT", raising=False)
                monkeypatch.delenv("GOOGLE_CLOUD_LOCATION", raising=False)
                vertex = {"provider": "vertex", "api_model_id": "gemini-3.8-flash",
                          "reasoning_effort": "medium", "active": False}
                response = await client.post("/admin/models", json=vertex, headers=HEADERS)
                assert response.status_code == 201 and response.json()["id"] == "vertex-gemini-3.8-flash"
                vertex_id = response.json()["id"]
                activation = f"/admin/models/{vertex_id}/activation"
                response = await client.put(activation, json={"active": True}, headers=HEADERS)
                assert response.status_code == 409 and "GOOGLE_CLOUD_PROJECT" in response.json()["detail"]
                monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "test-billing-project")
                response = await client.put(activation, json={"active": True}, headers=HEADERS)
                assert response.status_code == 200 and response.json()["enabled"]
                match = await client.post("/matches", json={"white": vertex_id, "black": model["id"]})
                assert match.status_code == 201
                expected_match_ids.add(match.json()["id"])
                snapshot = (await client.get("/matches/" + match.json()["id"])).json()["model_settings"]["white"]
                assert snapshot == {"id": vertex_id, "provider": "vertex", "api_model_id": "gemini-3.8-flash",
                                    "reasoning_effort": "medium"}
                self_play = await client.post("/matches", json={"white": model["id"], "black": model["id"]})
                assert self_play.status_code == 201
                expected_match_ids.add(self_play.json()["id"])
                assert (await client.get("/matches/" + self_play.json()["id"])).json()["model_settings"]["black"]["id"] == model["id"]
                response = await client.put("/admin/models/" + model["id"], json=profile, headers=HEADERS)
                assert response.status_code == 200
                saved = (await client.get("/models")).json()["models"][0]
                assert all(saved[k] == v for k, v in profile.items())
                assert saved["enabled"] == model["enabled"] and saved["reason"] == model["reason"]
                assert (await client.put("/admin/models/unknown", json=profile, headers=HEADERS)).status_code == 404
                assert (await client.put("/admin/models/" + model["id"], json={**profile, "enabled": True}, headers=HEADERS)).status_code == 422
                assert (await client.put("/admin/models/" + model["id"], json={**profile, "released": "2026-02-30"}, headers=HEADERS)).status_code == 422
                document = (await client.get("/rules")).json()
                assert [s["id"] for s in document["sections"]] == list(management.SECTION_IDS)
                document["sections"][0]["paragraphs"] = ["바뀐 규칙"]
                assert (await client.put("/admin/rules", json=document, headers=HEADERS)).json() == document
                assert (await client.get("/rules")).json() == document
                bad_rules = {**document, "sections": list(reversed(document["sections"]))}
                assert (await client.put("/admin/rules", json=bad_rules, headers=HEADERS)).status_code == 422
                schedule = {"white": model["id"], "black": defaults[1]["id"], "scheduled_at": "2026-12-12T12:00:00+09:00", "status": "draft", "note": "수동 일정"}
                response = await client.post("/admin/schedules", json=schedule, headers=HEADERS)
                assert response.status_code == 201
                created = response.json()
                assert created["scheduled_at"] in ("2026-12-12T03:00:00Z", "2026-12-12T03:00:00+00:00")
                path = "/admin/schedules/" + created["id"]
                assert (await client.get("/schedules")).json()["schedules"] == []
                assert len((await client.get("/admin/schedules", headers=HEADERS)).json()["schedules"]) == 2
                for status in ("published", "cancelled"):
                    schedule["status"] = status
                    assert (await client.put(path, json=schedule, headers=HEADERS)).json()["status"] == status
                    assert (await client.get("/schedules")).json()["schedules"][0]["status"] == status
                for changes in ({"white": "unknown"}, {"scheduled_at": "2026-12-12T12:00:00"}, {"status": "running"}):
                    assert (await client.post("/admin/schedules", json={**schedule, **changes}, headers=HEADERS)).status_code == 422
                later = await client.post("/admin/schedules", json={**schedule, "scheduled_at": "2026-12-13T03:00:00Z"}, headers=HEADERS)
                assert later.status_code == 201
                first_page = (await client.get("/schedules?limit=1")).json()
                second_page = (await client.get("/schedules?limit=1&offset=1")).json()
                assert first_page["has_more"] and first_page["schedules"][0]["id"] == later.json()["id"]
                assert not second_page["has_more"] and second_page["schedules"][0]["id"] == created["id"]
                assert (await client.get("/schedules?limit=0")).status_code == 422
                async with db.connect() as conn:
                    assert {str(match_id) for match_id in await conn.scalars(sa.select(store.matches.c.id))} == expected_match_ids
                    assert await conn.scalar(sa.select(sa.func.count()).select_from(store.events)) == 0
                async def concurrent_registration():
                    async with db.begin() as conn:
                        return await registry.register(conn, registry.ModelRegistrationInput(
                            provider="baze", api_model_id="gpt-race", reasoning_effort="medium", active=False))
                results = await asyncio.gather(concurrent_registration(), concurrent_registration())
                assert sum(result is not None for result in results) == 1
        finally:
            await db.dispose()
            async with admin.begin() as conn:
                await conn.execute(sa.schema.DropSchema(schema, cascade=True, if_exists=True))
            await admin.dispose()
    asyncio.run(scenario())
