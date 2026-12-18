"""
Profile list pagination: /me/posts, /me/comments, /users/{id}
Ensures total count + page slicing contract for deploy verification.
"""
import sys
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded

# Avoid native python-magic load during forum import (Windows / CI).
_magic = MagicMock()
_magic.from_buffer = MagicMock(return_value="image/png")
sys.modules.setdefault("magic", _magic)

from app.api.routes import profile as profile_router  # noqa: E402
from app.api.deps import get_current_user_completed, get_optional_current_user  # noqa: E402
from app.core.limiter import limiter  # noqa: E402
from app.db.session import get_async_session  # noqa: E402


def _rows(*items):
    result = MagicMock()
    result.all.return_value = items
    return result


def _post(i: int, total: int):
    return SimpleNamespace(
        id=uuid.uuid4(),
        public_id=f"p{i}",
        title=f"Title {i}",
        body_preview="x" * 50,
        _total=total,
        created_at=datetime(2020, 1, 1 + i, tzinfo=timezone.utc),
        updated_at=datetime(2020, 1, 1 + i, tzinfo=timezone.utc),
        board_category=None,
    )


def _comment(i: int, post, total: int):
    return SimpleNamespace(
        id=uuid.uuid4(),
        body=f"comment {i}",
        created_at=datetime(2020, 2, 1 + i, tzinfo=timezone.utc),
        post_id=post.id,
        post_public_id=post.public_id,
        post_title=post.title,
        post_board_category=post.board_category,
        _total=total,
    )


@pytest.fixture()
def app_me():
    app = FastAPI()
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    app.include_router(profile_router.router, prefix="/api/v1")

    user_id = uuid.uuid4()
    me = SimpleNamespace(id=user_id, signup_completed=True)

    async def override_me():
        return me

    mock_session = MagicMock()
    mock_session.execute = AsyncMock(return_value=_rows(*(_post(i, 12) for i in range(6, 1, -1))))

    async def override_db():
        yield mock_session

    app.dependency_overrides[get_current_user_completed] = override_me
    app.dependency_overrides[get_async_session] = override_db

    yield app
    app.dependency_overrides.clear()


@pytest.mark.anyio
async def test_me_posts_returns_total_and_second_page(app_me):
    async with AsyncClient(transport=ASGITransport(app=app_me), base_url="http://test") as client:
        resp = await client.get("/api/v1/me/posts", params={"page": 2, "page_size": 5})
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 12
    assert len(data["items"]) == 5
    assert data["items"][0]["title"] == "Title 6"


@pytest.fixture()
def app_me_comments():
    app = FastAPI()
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    app.include_router(profile_router.router, prefix="/api/v1")

    user_id = uuid.uuid4()
    me = SimpleNamespace(id=user_id, signup_completed=True)

    post = _post(0, 3)
    mock_session = MagicMock()
    mock_session.execute = AsyncMock(return_value=_rows(*(_comment(i, post, 10) for i in range(4, -1, -1))))

    async def override_db():
        yield mock_session

    app.dependency_overrides[get_current_user_completed] = lambda: me
    app.dependency_overrides[get_async_session] = override_db

    yield app
    app.dependency_overrides.clear()


@pytest.mark.anyio
async def test_me_comments_returns_total_and_page(app_me_comments):
    async with AsyncClient(transport=ASGITransport(app=app_me_comments), base_url="http://test") as client:
        resp = await client.get("/api/v1/me/comments", params={"page": 2, "page_size": 5})
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == 10
    assert len(data["items"]) == 5
    assert data["items"][0]["body"] == "comment 4"


@pytest.fixture()
def app_public_user():
    app = FastAPI()
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
    app.include_router(profile_router.router, prefix="/api/v1")

    target_id = uuid.uuid4()

    user_row = SimpleNamespace(
        id=target_id,
        public_id="pubu1",
        display_name="Public",
        avatar_url=None,
        profile_public=True,
        created_at=datetime.now(timezone.utc),
    )

    mock_session = MagicMock()
    mock_session.execute = AsyncMock(side_effect=[
        _rows(*(_post(i, 8) for i in (4, 3, 2))),
        _rows(_comment(2, _post(0, 8), 4)),
    ])
    mock_session.get = AsyncMock(return_value=user_row)

    async def override_db():
        yield mock_session

    async def override_optional():
        return None

    app.dependency_overrides[get_async_session] = override_db
    app.dependency_overrides[get_optional_current_user] = override_optional

    yield app, str(target_id)
    app.dependency_overrides.clear()


@pytest.mark.anyio
async def test_user_public_profile_posts_comments_totals(app_public_user):
    app, user_id = app_public_user
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.get(
            f"/api/v1/users/{user_id}",
            params={"posts_page": 2, "posts_page_size": 3, "comments_page": 2, "comments_page_size": 1},
        )
    assert resp.status_code == 200
    data = resp.json()
    assert data["id"] == user_id
    assert data["posts_total"] == 8
    assert len(data["posts"]) == 3
    assert data["posts"][0]["title"] == "Title 4"
    assert data["comments_total"] == 4
    assert len(data["comments"]) == 1
    assert data["comments"][0]["body"] == "comment 2"
