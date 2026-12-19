import errno
import logging

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.exc import OperationalError
from sqlalchemy.exc import TimeoutError as PoolTimeout

from app.api.routes import forum, games
from app.core.config import settings
from app.db import session
from app.main import app
from app.shared.services.lichess import LichessRateLimitedError


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, forum.get_async_session, lambda: None)
    return AsyncClient(transport=ASGITransport(app=app), base_url="http://test")


@pytest.mark.anyio
@pytest.mark.parametrize(("path", "mib"), [("upload", 5), ("forum/upload", 5), ("forum/recognize-board", 10)])
async def test_upload_stops_before_spooling_a_long_body(client, path, mib):
    chunk = b"x" * (256 * 1024)
    consumed = 0

    async def stream():
        nonlocal consumed
        yield b'--edge\r\nContent-Disposition: form-data; name="file"; filename="board.png"\r\n\r\n'
        for _ in range(mib * 4 + 4):
            consumed += 1
            yield chunk
        yield b"\r\n--edge--\r\n"

    headers = {"Content-Type": "multipart/form-data; boundary=edge"}
    async with client:
        for declared in (True, False):
            consumed = 0
            if declared:
                headers["Content-Length"] = str((mib + 1) * 1024 * 1024)
            else:
                del headers["Content-Length"]
            response = await client.post(f"/api/v1/{path}", content=stream(), headers=headers)
            assert response.status_code == 400
            assert response.json() == {"detail": "File too large"}
            assert "no-store" in response.headers["cache-control"]
            assert consumed == (0 if declared else mib * 4 + 1)


@pytest.mark.anyio
async def test_bad_query_keeps_field_diagnostic_but_not_input(client):
    async with client:
        response = await client.get("/api/v1/games/lichess/player", params={"max_games": "private-marker"})
    assert response.status_code == 422
    error = response.json()["detail"][0]
    assert error["loc"] == ["query", "max_games"] and error["msg"]
    assert "private-marker" not in response.text
    assert "no-store" in response.headers["cache-control"]


@pytest.mark.anyio
async def test_validation_keeps_known_paths_but_not_submitted_keys(client, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, forum.get_current_user_completed, lambda: None)
    monkeypatch.setitem(app.dependency_overrides, forum.get_token_payload, lambda: {})
    async with client:
        notes = await client.post("/api/v1/forum/saved/drafts", json={
            "title": "Draft", "paper": {"notes": {"private-key": 4, "12": []}},
        })
        profile = await client.patch("/api/v1/me/profile", json={"customization": {"private-key": True}})
    for response in (notes, profile):
        assert response.status_code == 422 and "private-key" not in response.text
    assert [item["loc"] for item in notes.json()["detail"]] == [
        ["body", "paper", "notes"], ["body", "paper", "notes", "12"],
    ]
    assert profile.json()["detail"][0]["loc"] == ["body", "customization"]


@pytest.mark.anyio
async def test_unpaired_surrogates_rejected_before_optional_profile_and_draft_fields_reach_storage(client, monkeypatch):
    monkeypatch.setitem(app.dependency_overrides, forum.get_current_user_completed, lambda: None)
    monkeypatch.setitem(app.dependency_overrides, forum.get_token_payload, lambda: {})
    headers = {"Content-Type": "application/json"}
    async with client:
        draft = await client.post("/api/v1/forum/saved/drafts", headers=headers,
                                  content=br'{"title":"Draft","pgn_text":"1. e4 {private-\udfff} *"}')
        profile = await client.patch("/api/v1/me/profile", headers=headers,
                                     content=br'{"display_name":"private-\ud800"}')
    for response, field in [(draft, "pgn_text"), (profile, "display_name")]:
        assert response.status_code == 422 and "private-" not in response.text
        assert response.json()["detail"][0]["loc"] == ["body", field]


@pytest.mark.anyio
async def test_browser_can_read_retry_delay_only_from_an_allowed_origin(client, monkeypatch):
    async def limited(*args, **kwargs):
        raise LichessRateLimitedError("Lichess", 87)

    monkeypatch.setattr(games, "load_games", limited)
    path = "/api/v1/games/lichess/player"
    allowed = settings.ALLOWED_ORIGINS[0]
    async with client:
        response = await client.get(path, headers={"Origin": allowed})
        denied = await client.get(path, headers={"Origin": "https://outside.invalid"})
    assert response.status_code == 503 and response.headers["retry-after"] == "87"
    assert response.headers["access-control-allow-origin"] == allowed
    assert "retry-after" in response.headers["access-control-expose-headers"].lower().split(", ")
    assert "access-control-allow-origin" not in denied.headers


@pytest.mark.anyio
async def test_access_logs_only_include_route_templates(client, caplog):
    caplog.set_level(logging.INFO)
    access = logging.getLogger("uvicorn.access")
    async with client:
        for path in ("/api/v1/games/lichess/private-marker", "/private-marker"):
            response = await client.get(path, params={"max_games": "secret-query"})
            access.info('%s - "%s %s HTTP/%s" %d', "local", "GET", str(response.url), "1.1", response.status_code)
    assert "/api/v1/games/{platform}/{username}" in caplog.text
    assert "<unmatched>" in caplog.text
    assert "private-marker" not in caplog.text and "secret-query" not in caplog.text


@pytest.mark.anyio
async def test_cache_scope_for_games_shared_drafts_and_authenticated_requests(client, monkeypatch):
    async def shared_draft(db, token):
        return {"title": "Private draft"}

    async def empty_history(*args, **kwargs):
        return []

    monkeypatch.setattr(forum.saved_articles, "shared_draft", shared_draft)
    monkeypatch.setattr(games, "load_games", empty_history)
    async with client:
        draft = await client.get("/api/v1/forum/shared/test")
        history = await client.get("/api/v1/games/lichess/player")
        authenticated = await client.get("/health", headers={"Authorization": "Bearer test"})
        public = await client.get("/health")
    for response in (draft, history, authenticated):
        assert response.status_code == 200
        assert response.headers["cache-control"] == "private, no-store"
    assert "private" not in public.headers.get("cache-control", "")


@pytest.mark.anyio
async def test_anonymous_profile_aliases_have_the_same_revocation_policy(client, monkeypatch):
    async def public_profile(**kwargs):
        return {"id": "e86a4a24-bfb6-40e4-8447-8e12f3794e98", "public_id": "reader", "display_name": "Reader",
                "profile_public": True, "activity_visible": True}

    monkeypatch.setattr(forum.profile_service, "get_user_public_profile_handler", public_profile)
    async with client:
        for path in ("/api/v1/users/reader", "/api/v1/forum/users/reader"):
            response = await client.get(path)
            assert response.status_code == 200
            assert response.headers["cache-control"] == "private, no-store"


@pytest.mark.anyio
async def test_unconfigured_database_is_unavailable_not_an_unhandled_error(monkeypatch):
    monkeypatch.setattr(session, "engine", None)
    monkeypatch.setattr(session, "AsyncSessionLocal", None)
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        assert (await client.get("/health")).status_code == 200
        for path in ("users/reader", "forum/posts", "arena/matches"):
            response = await client.get(f"/api/v1/{path}")
            assert response.status_code == 503 and "DATABASE_URL" not in response.text
            assert "no-store" in response.headers["cache-control"]
            assert response.headers["x-content-type-options"] == "nosniff"


@pytest.mark.anyio
@pytest.mark.parametrize("error", [
    OperationalError("private query", {}, Exception("internal host")),
    PoolTimeout("internal connection pool"),
    ConnectionRefusedError(errno.ECONNREFUSED, "internal host"),
    OSError(errno.EADDRNOTAVAIL, "internal host"),
])
async def test_connection_error_preserves_security_headers_without_diagnostics(client, monkeypatch, error):
    async def disconnected(db, token):
        raise error

    monkeypatch.setattr(forum.saved_articles, "shared_draft", disconnected)
    async with client:
        response = await client.get("/api/v1/forum/shared/test")
    assert response.status_code == 503
    assert response.json() == {"detail": "Service temporarily unavailable"}
    assert response.headers["x-content-type-options"] == "nosniff"
    assert "no-store" in response.headers["cache-control"]
    assert int(response.headers["retry-after"]) > 0
