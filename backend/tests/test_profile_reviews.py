"""Provider provenance, final-pass awards and private My Page behavior."""
import asyncio
from datetime import datetime, timedelta, timezone
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
from threading import Event
from types import SimpleNamespace
from uuid import uuid4

import chess
from fastapi import Depends, FastAPI, HTTPException, Request
from httpx import ASGITransport, AsyncClient
import pytest
from pydantic import ValidationError
from sqlalchemy import func, select, text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from app.api.deps import get_current_user, get_optional_current_user, get_token_payload, upsert_user_from_claims
from app.api.routes import forum, game_analysis, profile, studies
from app.core.config import settings
from app.core.limiter import limiter
from app.core.security import create_access_token
from app.db.base import Base
from app.db.models.forum import (
    AccountDeletionSurvey, BrilliantCard, Comment, ModerationLog, Post, PostLike, Report,
    SavedAnalyzedGame, SavedArticle, User,
)
from app.db.models.study import Study
from app.db.session import get_async_session
from app.features.community.services import forum_read_service, saved_articles
from app.features.profile.services import profile_service, review_service
from app.features.profile.services.review_metrics import analysis_report, review_metrics
from app.features.profile.services.review_proof import sign_review_game, verify_review_game
from app.models.forum_schemas import ProfileUpdateRequest
from app.models.schemas import GameSummary, Platform

PGN = '''[White "Alice"]
[Black "Bob"]
[TimeControl "180+2"]
[Result "0-1"]

1. f3 {[%clk 0:00:30]} e5 {[%clk 0:00:10]} 2. g4 {[%clk 0:00:09.8]} Qh4# 0-1
'''


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def game(monkeypatch):
    monkeypatch.setattr(settings, "BRIDGE_JWT_SECRET", "test-only-review-key")
    return GameSummary(
        game_id="provider-game", platform=Platform.chessdotcom, white="Alice", black="Bob",
        result="win", time_class="blitz", pgn=PGN, rating_white=1570, rating_black=1510,
        opening_name="Fool's Mate", played_at=(datetime.now(timezone.utc) - timedelta(days=1)).isoformat(),
    )


def _moves():
    board = chess.Board()
    for index, (san, tier) in enumerate(zip(["f3", "e5", "g4", "Qh4#"], ["best", "brilliant", "blunder", "great"])):
        before = board.fen()
        uci = board.push_san(san).uci()
        yield {
            "color": "black" if index % 2 else "white", "halfmove": index, "move_number": index // 2 + 1,
            "fen_before": before, "fen_after": board.fen(), "san": san, "uci": uci, "tier": tier,
            "top_moves": [{"pv": ["e2e4", "g8f6", "d2d4", "e5d4"]}] if index == 2 else [],
            "played": {"pv": [uci, "d8h4"] if index == 2 else [uci]},
        }


def _engine(*, game_id, stockfish_depth, on_init, on_phase, on_move, on_preview, **_):
    def player(name, color, accuracy, counts):
        return SimpleNamespace(
            username=name, color=color, accuracy=accuracy, total_moves=2, avg_cp_loss=0,
            tier_counts=counts, tier_percentages={}, unclassified_moves=0,
        )

    result = SimpleNamespace(
        game_id=game_id, depth=8, engine="Stockfish", nodes_budget=1, opening={},
        white_analysis=player("Alice", "white", 51.1, {"best": 1, "blunder": 1}),
        black_analysis=player("Bob", "black", 99.5, {"brilliant": 1, "great": 1}),
    )
    on_init({"total_moves": 4, "depth": stockfish_depth})
    on_phase("preview", 8)
    for move in _moves():
        on_move({**move, "tier": "brilliant"})
    on_preview(result)
    result.depth = stockfish_depth
    on_phase("refining", stockfish_depth)
    for move in _moves():
        on_move(move)
    return result


def test_provider_proof_binds_identity_platform_id_and_exact_game(game):
    proof = sign_review_game(game, "Bob")
    digest = hashlib.sha256(PGN.encode()).hexdigest()
    check = verify_review_game(proof, game.platform, game.game_id, digest)
    assert check.color_for("aLIce") == "white" and check.perspective == "black"
    assert not verify_review_game(proof.replace("Alice", "Other"), game.platform, game.game_id, digest)
    assert not verify_review_game(proof, Platform.lichess, game.game_id, digest)
    assert not verify_review_game(proof, game.platform, "another-game", digest)
    assert not verify_review_game(proof, game.platform, game.game_id, hashlib.sha256(b"replacement").hexdigest())


@pytest.mark.parametrize("payload", [
    {"country_code": "XX"}, {"chesscom_username": "a/b"}, {"lichess_username": "-bad"},
    {"customization": {"badges": ["knight", "knight"]}}, {"customization": {"quill": "forged"}},
])
def test_invalid_profile_options_are_rejected(payload):
    with pytest.raises(ValidationError):
        ProfileUpdateRequest.model_validate(payload)


@pytest.mark.parametrize("rated", [True, False])
def test_report_rating_matches_record_chart_and_excludes_unrated_games(game, rated):
    game.platform = Platform.lichess
    game.rated = rated
    game.rating_change = -7
    game.pgn = '[BlackRatingDiff "+5"]\n' + PGN
    proof = sign_review_game(game, "Alice")
    source = verify_review_game(proof, game.platform, game.game_id, hashlib.sha256(game.pgn.encode()).hexdigest())
    final = {"white": {"accuracy": 51.1, "tier_counts": {}}, "black": {"accuracy": 99.5, "tier_counts": {}}}

    def row(owner, older=False):
        summary, report, _ = review_metrics(source, owner, game.pgn, final, list(_moves()))
        if older and rated:
            summary["rating"] = 1530
        return SimpleNamespace(id=uuid4(), game_id="old" if older else "latest", played_at=source.played_at,
                               platform=game.platform.value, summary=summary, report=report)

    for owner, expected in [("Alice", (1563, -7)), ("Bob", (1515, 5))]:
        single = analysis_report([row(owner)], game.platform)
        assert single.games == 1
        assert (single.rating, single.rating_change) == (expected if rated else (None, None))
        multi = analysis_report([row(owner), row(owner, True)], game.platform)
        assert multi.rating_change == (expected[0] - 1530 if rated else None)
    game.pgn = '[BlackRatingDiff "+-5"]\n' + PGN
    proof = sign_review_game(game, "Alice")
    source = verify_review_game(proof, game.platform, game.game_id, hashlib.sha256(game.pgn.encode()).hexdigest())
    assert analysis_report([row("Bob")], game.platform).rating_change is None


def test_invalid_clocks_do_not_change_the_review_or_count_as_time_pressure(game):
    pgn = (PGN.replace("180+2", "8" * 400).replace("0:00:30", "0:62:30")
           .replace("0:00:09.8", "0:00:09.8] [%emt 0:00:40"))
    game.pgn = pgn
    proof = sign_review_game(game, "Alice")
    source = verify_review_game(proof, game.platform, game.game_id, hashlib.sha256(pgn.encode()).hexdigest())
    final = {"white": {"accuracy": 51.1, "tier_counts": {}}, "black": {"accuracy": 99.5, "tier_counts": {}}}
    summary, report, _ = review_metrics(source, "Alice", pgn, final, list(_moves()))
    assert summary["time_control"] is None and summary["result"] == "loss"
    assert report["buckets"] == {"30+": [0, 0], "10-29": [0, 0], "<10": [1, 1]}


def test_link_and_real_missed_check_drill(game):
    proof = sign_review_game(game, "Bob")
    source = verify_review_game(proof, game.platform, game.game_id, hashlib.sha256(PGN.encode()).hexdigest())
    final = {"white": {"accuracy": 51.1, "tier_counts": {}}, "black": {"accuracy": 99.5, "tier_counts": {}}}
    moves = list(_moves())
    for username in (None, "Alice2"):
        _, report, cards = review_metrics(source, username, PGN, final, moves)
        assert report is None and not cards
    summary, report, cards = review_metrics(source, "ALICE", PGN, final, moves)
    assert not cards and summary["result"] == "loss" and summary["opponent"] == "Bob"
    assert report["buckets"] == {"30+": [1, 0], "10-29": [0, 0], "<10": [1, 1]}
    drill, = report["drills"]
    assert drill["missed_check"] and drill["ply"] == 3 and drill["san"] == "g4"
    assert drill["solution"] == ["e2e4", "g8f6", "d2d4"]
    board = chess.Board(drill["fen"])
    for uci in drill["solution"]:
        board.push_uci(uci)
    _, black_report, cards = review_metrics(source, "Bob", PGN, final, moves)
    assert black_report["buckets"]["10-29"] == [1, 0] and black_report["buckets"]["<10"] == [0, 0]
    assert [(card["ply"], card["san"]) for card in cards] == [(2, "e5")]

    def row(platform, rating):
        return SimpleNamespace(id=uuid4(), game_id=str(rating), played_at=source.played_at, platform=platform,
                               summary={**summary, "rating": rating}, report=report)

    single = analysis_report([row("chess.com", 1570), row("chess.com", 1552)], None)
    assert (single.rating, single.rating_change, single.missed_checks) == (1570, 18, 2)
    mixed = analysis_report([row("chess.com", 1570), row("lichess", 2040)], None)
    assert mixed.platform is None and mixed.rating is None and mixed.rating_change is None


@pytest.fixture(scope="module")
def isolated_postgres():
    if not all(shutil.which(name) for name in ("initdb", "pg_ctl")) or getattr(os, "geteuid", lambda: 0)() == 0:
        pytest.skip("Temporary PostgreSQL requires local server tools and a non-root Unix user")
    # Unix socket inside a private directory only. Never open the configured app database.
    with TemporaryDirectory(dir="/tmp") as root:
        cluster = str(Path(root) / "pg")
        subprocess.run(["initdb", "-U", "postgres", "-D", cluster, "-A", "trust", "-N", "-E", "UTF8"],
                       check=True, capture_output=True)
        ctl = ["pg_ctl", "-D", cluster, "-w", "-t", "5"]
        subprocess.run([*ctl, "-o", f"-F -h '' -k {root}", "-l", f"{root}/log", "start"], check=True)
        try:
            yield f"postgresql+asyncpg://postgres@/postgres?host={root}"
        finally:
            subprocess.run([*ctl, "-m", "immediate", "stop"], check=True)


@pytest.fixture
async def client(isolated_postgres, monkeypatch):
    engine = create_async_engine(isolated_postgres)
    sessions = async_sessionmaker(engine, expire_on_commit=False)
    monkeypatch.setattr(review_service, "AsyncSessionLocal", sessions)
    monkeypatch.setattr(game_analysis, "analyze_game_streaming", _engine)
    monkeypatch.setattr(game_analysis, "_analysis_stream_cache", game_analysis.OrderedDict())
    tables = [model.__table__ for model in (
        User, BrilliantCard, SavedAnalyzedGame, Post, SavedArticle, PostLike, Comment, Report, ModerationLog,
        AccountDeletionSurvey, Study,
    )]
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all, tables=tables)
    async with sessions.begin() as db:
        for name in ("first", "second"):
            db.add(User(public_id=name, provider="google", provider_account_id=name, display_name=name, signup_completed=True))

    async def session():
        async with sessions() as db:
            yield db

    async def current_user(request: Request, db=Depends(get_async_session)):
        return await db.scalar(select(User).where(User.public_id == request.headers["x-account"]))

    app = FastAPI()
    app.state.limiter = limiter
    app.include_router(profile.router)
    app.include_router(forum.router, prefix="/forum")
    app.include_router(studies.router)
    app.dependency_overrides[get_optional_current_user] = current_user
    app.include_router(game_analysis.router)
    app.dependency_overrides[get_async_session] = session
    app.dependency_overrides[get_current_user] = current_user

    async def token(request: Request):
        return {
            "provider": "google", "provider_account_id": request.headers.get("x-account"),
            "auth_time": int(datetime.now(timezone.utc).timestamp()),
        }

    app.dependency_overrides[get_token_payload] = token
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            yield client, sessions
    finally:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all, tables=tables)
        await engine.dispose()


@pytest.mark.anyio
async def test_withdrawal_retries_remove_only_the_signed_in_account_and_record_one_survey(client):
    http, sessions = client
    body = {"reason_code": "low_usage", "additional_feedback": "  Left once  "}
    assert (await http.post("/me/withdraw", json=body)).status_code == 401
    http.headers["x-account"] = "first"
    async with sessions.begin() as db:
        db.add(User(public_id="other", provider="discord", provider_account_id="first", display_name="Other"))
        first = await db.scalar(select(User).where(User.public_id == "first"))
        second = await db.scalar(select(User).where(User.public_id == "second"))
        post = Post(public_id="withdrawn", author_id=first.id, title="Personal", body="Removed on withdrawal")
        db.add(post)
        await db.flush()
        db.add(Comment(post_id=post.id, author_id=second.id, body="Reply"))
    results = await asyncio.gather(*(http.post(path, json=body) for path in ("/me/withdraw", "/forum/me/withdraw")))
    assert [resp.status_code for resp in results] == [204, 204]
    assert (await http.post("/me/withdraw", json=body)).status_code == 204
    async with sessions() as db:
        assert set(await db.scalars(select(User.public_id))) == {"second", "other"}
        assert await db.scalar(select(func.count()).select_from(Post)) == 0
        assert await db.scalar(select(func.count()).select_from(Comment)) == 0
        survey, = await db.scalars(select(AccountDeletionSurvey))
        assert (survey.reason_code, survey.additional_feedback) == ("low_usage", "Left once")


@pytest.mark.anyio
async def test_concurrent_first_session_requests_share_one_identity(client):
    _, sessions = client
    claims = {"provider": "lichess", "provider_account_id": "first-login", "name": "Same user"}

    async def authenticate():
        async with sessions() as db:
            return await upsert_user_from_claims(db, claims)

    users = await asyncio.gather(*(authenticate() for _ in range(5)))
    assert len({user.id for user in users}) == 1
    assert all(user.public_id and not user.signup_completed for user in users)
    async with sessions.begin() as db:
        user = await db.get(User, users[0].id)
        user.display_name = "Chosen nickname"
        user.signup_completed = True
        user.avatar_sync_oauth = False
        user.avatar_url = "/chess/knight.png"
    claims["picture"] = "https://example.org/changed.png"
    returning = await authenticate()
    assert (returning.display_name, returning.avatar_url) == ("Chosen nickname", "/chess/knight.png")


@pytest.mark.anyio
async def test_protected_author_permissions_match_detail_and_writes(client, monkeypatch):
    http, sessions = client
    monkeypatch.setattr(settings, "FORUM_PROTECTED_ADMIN_EMAIL", "owner@example.org")
    async with sessions.begin() as db:
        owner = await db.scalar(select(User).where(User.public_id == "first"))
        owner.role, owner.email = "admin", "Owner@Example.org"
        staff = await db.scalar(select(User).where(User.public_id == "second"))
        staff.role = "admin"
        post = Post(author_id=owner.id, public_id="policy", title="Protected", body="Original")
        db.add(post)
        await db.flush()
        comment = Comment(post_id=post.id, author_id=owner.id, body="Answer")
        db.add(comment)

    http.headers["x-account"] = "second"
    detail = (await http.get("/forum/posts/policy")).json()
    assert not detail["can_edit"] and not detail["comments"][0]["can_edit"]
    assert detail["comments"][0]["revision"] is None
    assert "email" not in detail["author"] and "email" not in detail["comments"][0]["author"]
    for path in (f"/forum/posts/{post.id}", f"/forum/comments/{comment.id}"):
        assert (await http.patch(path, json={"body": "Other"})).status_code == 403
        assert (await http.delete(path)).status_code == 403
    assert (await http.post(f"/forum/admin/posts/{post.id}/hide", json={"reason": "test"})).status_code == 403
    assert (await http.post(f"/forum/admin/posts/{post.id}/restore")).status_code == 403
    assert (await http.post(f"/forum/admin/comments/{comment.id}/hide", json={"reason": "test"})).status_code == 403
    for field, item in (("post_id", post), ("comment_id", comment)):
        report = {field: str(item.id), "reason": "protected"}
        assert (await http.post("/forum/reports", json=report)).status_code == 403

    http.headers["x-account"] = "first"
    detail = (await http.get("/forum/posts/policy")).json()
    assert detail["can_edit"] and detail["body"] == "Original"
    assert detail["comments"][0]["can_edit"] and detail["comments"][0]["body"] == "Answer"
    assert (await http.patch(f"/forum/comments/{comment.id}", json={"body": "Revised"})).status_code == 200
    assert (await http.patch(f"/forum/posts/{post.id}", json={"body": "New"})).status_code == 200
    assert (await http.post(f"/forum/admin/posts/{post.id}/hide", json={"reason": "test"})).status_code == 200
    assert (await http.get("/forum/posts/policy")).status_code == 404
    assert (await http.post(f"/forum/admin/posts/{post.id}/restore")).status_code == 200
    assert (await http.post(f"/forum/admin/comments/{comment.id}/hide", json={"reason": "test"})).status_code == 200
    detail = (await http.get("/forum/posts/policy")).json()
    assert detail["body"] == "New" and detail["comments"] == []


@pytest.mark.anyio
async def test_unauthored_content_can_still_be_reported_and_moderated(client):
    http, sessions = client
    async with sessions.begin() as db:
        staff = await db.scalar(select(User).where(User.public_id == "second"))
        staff.role = "moderator"
        post = Post(public_id="guest", title="Guest", body="Post")
        db.add(post)
        await db.flush()
        comment = Comment(post_id=post.id, body="Guest")
        db.add(comment)
    http.headers["x-account"] = "first"
    for field, item in (("post_id", post), ("comment_id", comment)):
        report = {field: str(item.id), "reason": "guest message"}
        assert (await http.post("/forum/reports", json=report)).status_code == 201
    http.headers["x-account"] = "second"
    detail = (await http.get("/forum/posts/guest")).json()
    assert detail["can_edit"] and detail["comments"][0]["can_edit"]
    assert (await http.delete(f"/forum/comments/{comment.id}")).status_code == 204
    assert (await http.delete(f"/forum/posts/{post.id}")).status_code == 204


@pytest.mark.anyio
async def test_ambiguous_oauth_email_never_selects_an_account_to_delete(client):
    _, sessions = client
    async with sessions.begin() as db:
        for account in ("first", "second"):
            user = await db.scalar(select(User).where(User.public_id == account))
            user.email = "repeat@example.org"
            user.signup_completed = False

    async with sessions() as db:
        with pytest.raises(HTTPException) as err:
            await upsert_user_from_claims(db, {
                "provider": "discord", "provider_account_id": "third", "email": "repeat@example.org",
            })
    assert err.value.status_code == 409
    assert err.value.detail == {"code": "EMAIL_CONFLICT", "masked_email": "re****@example.org"}
    async with sessions() as db:
        assert set(await db.scalars(select(User.public_id))) == {"first", "second"}


@pytest.mark.anyio
async def test_consent_checks_normalized_email_without_removing_case_variants(client):
    http, sessions = client
    async with sessions.begin() as db:
        user = await db.scalar(select(User).where(User.public_id == "first"))
        user.signup_completed = False
        user.email = "MixedCase@example.org"
    async with sessions() as db:
        await upsert_user_from_claims(db, {
            "provider": "google", "provider_account_id": "second", "email": "mixedcase@example.org",
        })
    http.headers["x-account"] = "first"
    profile = (await http.get("/me")).json()
    assert profile["email_conflict"] and profile["masked_conflict_email"] == "mi*******@example.org"
    response = await http.post("/signup", json={"display_name": "Other name", "agree_terms": True})
    assert response.status_code == 409
    http.headers["x-account"] = "second"
    assert not (await http.get("/me")).json()["email_conflict"]


@pytest.mark.anyio
async def test_late_provider_refresh_preserves_consent_and_a_manual_photo(client):
    _, sessions = client
    claims = {"provider": "lichess", "provider_account_id": "in-flight", "name": "Old name"}
    async with sessions() as late:
        before = await upsert_user_from_claims(late, claims)
        assert not before.signup_completed and before.avatar_sync_oauth
        async with sessions.begin() as other:
            current = await other.get(User, before.id)
            current.signup_completed = True
            current.display_name = "My nickname"
            current.avatar_sync_oauth = False
            current.avatar_url = "/chess/pieces/wN.svg"

        refreshed = await upsert_user_from_claims(late, {
            **claims, "name": "Provider name", "picture": "https://example.org/new.png",
        })
        assert refreshed.signup_completed
        assert (refreshed.display_name, refreshed.avatar_url) == ("My nickname", "/chess/pieces/wN.svg")
    async with sessions() as verify:
        saved = await verify.get(User, before.id)
        assert (saved.display_name, saved.avatar_url) == ("My nickname", "/chess/pieces/wN.svg")


@pytest.mark.anyio
async def test_unchanged_claims_do_not_wait_for_profile_writers(client):
    _, sessions = client
    claims = {"provider": "google", "provider_account_id": "first", "name": "Account name"}
    async with sessions.begin() as writer, sessions() as reader:
        await writer.scalar(select(User).where(User.public_id == "first").with_for_update())
        await reader.execute(text("SET LOCAL lock_timeout = '200ms'"))
        user = await upsert_user_from_claims(reader, claims)
        assert user.display_name == "first"
        assert not reader.in_transaction()

    async with sessions() as reader:
        claims["picture"] = "https://example.org/fresh.png"
        synced = await upsert_user_from_claims(reader, claims)
        assert (synced.display_name, synced.avatar_url) == ("first", claims["picture"])


@pytest.mark.anyio
async def test_concurrent_signup_and_lost_response_cannot_reset_a_completed_profile(client):
    http, sessions = client
    http.headers["x-account"] = "first"
    async with sessions.begin() as db:
        user = await db.scalar(select(User).where(User.public_id == "first"))
        user.signup_completed = False

    async def submit(path, name):
        return await http.post(path, json={"display_name": name, "agree_terms": True})

    a, b = await asyncio.gather(submit("/signup", "First tab"), submit("/forum/signup", "Second tab"))
    assert a.status_code == b.status_code == 200
    assert a.json()["display_name"] == b.json()["display_name"] in {"First tab", "Second tab"}
    async with sessions.begin() as db:
        user = await db.scalar(select(User).where(User.public_id == "first"))
        accepted = user.terms_accepted_at
        user.avatar_url = "/chess/knight.png"
    assert (await http.patch("/me/profile", json={"display_name": "Chosen name"})).status_code == 200
    retry = await submit("/signup", "Late tab")
    assert retry.json()["display_name"] == "Chosen name"
    assert retry.json()["avatar_url"] == "/chess/knight.png"
    async with sessions() as db:
        user = await db.scalar(select(User).where(User.public_id == "first"))
        assert user.terms_accepted_at == accepted and user.display_name_changed_at is not None


@pytest.mark.anyio
async def test_stale_authenticated_profile_respects_new_cooldown_and_partial_customization(client):
    http, sessions = client
    http.headers["x-account"] = "first"
    async with sessions() as db:
        stale = await db.scalar(select(User).where(User.public_id == "first"))
        await db.commit()
        changed = await http.patch("/me/profile", json={"display_name": "First change"})
        assert changed.status_code == 200
        with pytest.raises(HTTPException) as blocked:
            await profile_service.update_my_profile_handler(
                request=None, payload=ProfileUpdateRequest(display_name="Second change"), claims={}, db=db, me=stale,
            )
        assert blocked.value.status_code == 400
        await db.rollback()

    async with sessions() as db:
        stale = await db.scalar(select(User).where(User.public_id == "first"))
        await db.commit()
        assert (await http.patch("/me/profile", json={"customization": {"badges": []}})).status_code == 200
        await profile_service.update_my_profile_handler(
            request=None, payload=ProfileUpdateRequest(customization={"title": "tactician"}), claims={}, db=db, me=stale,
        )
    profile = (await http.get("/me")).json()
    assert profile["display_name"] == "First change" and profile["customization"]["badges"] == []


@pytest.mark.anyio
async def test_profile_activity_handles_ties_moderation_and_empty_later_pages(client):
    http, sessions = client
    http.headers["x-account"] = "first"
    async with sessions.begin() as db:
        user = await db.scalar(select(User).where(User.public_id == "first"))
        post = Post(public_id="p", author_id=user.id, title="Entry", body="가" * 500)
        db.add(post)
        await db.flush()
        for i in range(4):
            db.add(Comment(post_id=post.id, author_id=user.id, body=str(i), is_hidden=i == 3))

    page1 = (await http.get("/me/comments?page_size=2")).json()
    page2 = (await http.get("/me/comments?page=2&page_size=2")).json()
    assert {c["body"] for c in page1["items"] + page2["items"]} == {"0", "1", "2", "3"}
    assert (await http.get("/me/comments?page=3&page_size=2")).json() == {"total": 4, "items": []}
    public = (await http.get("/users/first")).json()
    assert public["comments_total"] == 3 and all(c["body"] != "3" for c in public["comments"])
    assert public["posts"][0]["body_preview"] == "가" * 280 + "…"
    empty = (await http.get("/users/first?posts_page=4&comments_page=4")).json()
    assert (empty["posts_total"], empty["comments_total"]) == (1, 3)
    assert empty["posts"] == empty["comments"] == []


@pytest.mark.anyio
@pytest.mark.parametrize("moderation", ["hide", "delete"])
async def test_removed_answers_and_threads_disappear_from_public_activity(client, moderation):
    http, sessions = client
    async with sessions.begin() as db:
        author = await db.scalar(select(User).where(User.public_id == "first"))
        responder = await db.scalar(select(User).where(User.public_id == "second"))
        author.role = "admin"
        post = Post(author_id=author.id, public_id="thread", board_category="question", title="Topic")
        db.add(post)
        await db.flush()
        answer = Comment(post_id=post.id, author_id=responder.id, body="Accepted")
        db.add(answer)
        await db.flush()
        post.accepted_comment_id = answer.id
        db.add(Comment(post_id=post.id, author_id=responder.id, body="Reply", parent_comment_id=answer.id))

    http.headers["x-account"] = "first"
    detail = (await http.get("/forum/posts/thread")).json()
    assert detail["accepted_comment_id"] == str(answer.id) and detail["comment_count"] == 1
    for target in (f"comments/{answer.id}", f"posts/{post.id}"):
        if moderation == "hide":
            assert (await http.post(f"/forum/admin/{target}/hide", json={"reason": "removed"})).status_code == 200
        else:
            assert (await http.delete(f"/forum/{target}")).status_code == 204
        if target.startswith("comments/"):
            detail = (await http.get("/forum/posts/thread")).json()
            assert detail["accepted_comment_id"] is None and detail["comment_count"] == 0
            assert [c["body"] for c in detail["comments"]] == ["Reply"]
            assert (await http.get("/forum/board/posts")).json()["items"][0]["comment_count"] == 0
            assert (await http.get("/users/second")).json()["comments_total"] == 1

    assert (await http.get("/forum/posts/thread")).status_code == 404
    assert (await http.get("/forum/board/posts")).json()["items"] == []
    http.headers["x-account"] = "second"
    for url in ("/me/comments", "/forum/me/comments"):
        assert (await http.get(url)).json() == {"total": 0, "items": []}
    assert (await http.get("/users/second")).json()["comments_total"] == 0
    assert (await http.get("/users/first")).json()["posts_total"] == 0


@pytest.mark.anyio
async def test_expired_or_invalid_credentials_never_publish_as_guest(client, monkeypatch):
    _, sessions = client
    monkeypatch.setattr(settings, "JWT_SECRET", "fixture-only-key-for-posting-with-a-session")
    monkeypatch.setattr(settings, "BRIDGE_JWT_SECRET", "")
    claims = dict(sub="google:first", provider="google", provider_account_id="first",
                  email=None, name="First", picture=None)
    expired = create_access_token(**claims, expires_delta=timedelta(minutes=-1))
    renewed = create_access_token(**claims, expires_delta=timedelta(minutes=5))

    async def connection():
        async with sessions() as db:
            yield db

    # Use the real auth dependencies for both signed and guest requests.
    app = FastAPI()
    app.state.limiter = limiter
    app.include_router(forum.router)
    app.dependency_overrides[get_async_session] = connection
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as http:
        article = {"title": "Author", "body": "Post"}
        post = await http.post("/posts", json=article)
        assert post.status_code == 201
        url = f"/posts/{post.json()['id']}"
        assert (await http.get(url, headers={"Authorization": f"Bearer {expired}"})).status_code == 200
        for path, body in [("/posts", article), ("/board/posts", {**article, "kind": "free"}),
                           (url + "/comments", {"body": "Comment"})]:
            for auth in [f"Bearer {expired}", "Bearer malformed", "Basic invalid", ""]:
                result = await http.post(path, json=body, headers={"Authorization": auth})
                assert result.status_code == 401
            signed = await http.post(path, json=body, headers={"Authorization": f"Bearer {renewed}"})
            assert signed.status_code == 201
        assert (await http.post(url + "/comments", json={"body": "Guest"})).status_code == 201

    async with sessions() as db:
        owner = await db.scalar(select(User.id).where(User.public_id == "first"))
        authors = list(await db.scalars(select(Post.author_id)))
        assert authors.count(None) == 1 and authors.count(owner) == 2 and len(authors) == 3
        comments = (await db.execute(select(Comment.body, Comment.author_id))).all()
        assert sorted(comments) == [("Comment", owner), ("Guest", None)]


@pytest.mark.anyio
async def test_unstorable_text_does_not_consume_drafts_or_change_published_content(client):
    http, sessions = client
    http.headers["x-account"] = "first"
    drafts = "/forum/saved/drafts"
    article = {"title": "한글", "body": "본문\t𠮷\n두 번째 줄", "pgn_text": '1. e4 {%lab-note "first\\u0000last"} *'}
    saved = (await http.post(drafts, json=article)).json()
    for patch in ({"title": " "}, {"body": " \n"}, {"pgn_text": "1. e4 {\0} *"},
                  {"paper": {"notes": {"1": "first\0last"}}}, {"paper": {"opening": "a\0b"}}):
        result = await http.post("/forum/posts", json={**article, **patch, "draft_id": saved["id"]})
        assert result.status_code == 422
    assert (await http.post(drafts, json={"title": "Draft", "body": "x\0y"})).status_code == 422
    draft = (await http.get(f"{drafts}/{saved['id']}")).json()["draft"]
    assert draft["pgn_text"] == article["pgn_text"]
    created = (await http.post("/forum/posts", json=article)).json()
    path = f"/forum/posts/{created['id']}"
    assert (await http.patch(path, json={"body": "first\0last"})).status_code == 422
    assert (await http.post(f"{path}/comments", json={"body": "x\0y"})).status_code == 422
    assert (await http.patch(path, json={"board_annotations": {"emojis": {"e4": "a\0"}}})).status_code == 400
    bad_layer = br'{"board_annotations":{"byPly":{"1":{"emojis":{"e4":"\ud800"}}}}}'
    assert (await http.patch(path, content=bad_layer, headers={"Content-Type": "application/json"})).status_code == 400
    assert (await http.patch(path, json={"pgn_text": " \n ", "fen_initial": " "})).status_code == 200
    detail = (await http.get(path)).json()
    assert detail["pgn_text"] is None and detail["fen_initial"] is None
    assert detail["body"] == article["body"] and not detail["comments"]
    assert (await http.patch("/me/profile", json={"display_name": "x\0y"})).status_code == 422
    async with sessions() as db:
        assert await db.scalar(select(func.count()).select_from(Post)) == 1
        assert await db.scalar(select(func.count()).select_from(SavedArticle)) == 1


@pytest.mark.anyio
async def test_replay_annotations_have_unique_addressable_squares_and_ply_keys(client):
    http, _ = client
    http.headers["x-account"] = "first"
    layer = {"emojis": {"a1": "!"}, "highlights": {"h8": "rgba(255,220,100,0.45)"}}
    article = {"title": "Notes", "body": "Two positions", "pgn_text": "1. e4 *",
               "board_annotations": {**layer, "byPly": {"0": layer, "1": layer}},
               "paper": {"notes": {"0": "Start", "1": "e4"}}}
    saved = (await http.post("/forum/saved/drafts", json=article)).json()
    for alias in ("01", "١", "１"):
        for patch, status in [({"board_annotations": {"byPly": {alias: layer}}}, 400),
                              ({"paper": {"notes": {alias: "Invisible"}}}, 422)]:
            result = await http.post("/forum/posts", json={**article, **patch, "draft_id": saved["id"]})
            assert result.status_code == status
    draft = (await http.get(f"/forum/saved/drafts/{saved['id']}")).json()["draft"]
    assert draft["board_annotations"] == article["board_annotations"]
    created = (await http.post("/forum/posts", json={**draft, "draft_id": saved["id"]})).json()
    path = f"/forum/posts/{created['id']}"
    for invalid in ({"emojis": {"e4\n": "!"}}, {"byPly": {"1": {"highlights": {"h8\n": layer["highlights"]["h8"]}}}},
                    {"byPly": {"2001": layer}}, {"byPly": {str(i): layer for i in range(401)}}):
        assert (await http.patch(path, json={"board_annotations": invalid})).status_code == 400
    result = (await http.get(path)).json()
    assert result["board_annotations"] == article["board_annotations"]
    assert result["paper"]["notes"] == article["paper"]["notes"]


@pytest.mark.anyio
async def test_counts_and_search_exclude_moderated_articles(client):
    http, sessions = client
    http.headers["x-account"] = "first"
    async with sessions.begin() as db:
        author = await db.scalar(select(User).where(User.public_id == "first"))
        for index, topic in enumerate(("tactics", "strategy", "endgame")):
            db.add(Post(
                author_id=author.id, public_id=topic, title="Pinned", body="Text", paper={"topic": topic},
                is_hidden=index == 1, deleted_at=datetime.now(timezone.utc) if index == 2 else None,
            ))
    response = (await http.get("/forum/posts?q=Pinned&counts=true")).json()
    assert [item["title"] for item in response["items"]] == ["Pinned"]
    assert response["counts"] == {"all": 1, "research": 1, "tactics": 1}
    assert (await http.get("/forum/posts?topic=strategy")).json()["items"] == []


@pytest.mark.anyio
async def test_invalid_search_text_ids_and_out_of_range_pages_are_rejected_before_db_queries(client):
    http, _ = client
    http.headers["x-account"] = "first"
    for path in ("/studies", "/me/posts", "/me/analyzed-games", "/forum/saved", "/forum/posts", "/forum/board/posts"):
        assert (await http.get(path, params={"q": "a\0b"})).status_code == 422, path
        assert (await http.get(path, params={"q": "  "})).status_code == 200, path
    for path in ("/users/", "/forum/users/", "/forum/posts/", "/forum/shared/"):
        assert (await http.get(path + "a%00b")).status_code == 422, path
        assert (await http.get(path + "unknown")).status_code == 404, path
    for path in ("/me/posts", "/me/comments", "/me/analyzed-games", "/me/brilliant-cards",
                 "/forum/me/posts", "/forum/me/comments", "/forum/saved", "/studies"):
        assert (await http.get(path, params={"page": 100_000})).status_code == 200, path
        for page in (0, 100_001, 2 ** 64):
            assert (await http.get(path, params={"page": page})).status_code == 422, path
    for path in ("/users/first", "/forum/users/first"):
        for key in ("posts_page", "comments_page"):
            assert (await http.get(path, params={key: 100_001})).status_code == 422


@pytest.mark.anyio
async def test_history_search_treats_game_id_wildcards_as_text(client):
    http, _ = client
    http.headers["x-account"] = "first"
    for key in ("id%1", "id_1", "idA1"):
        response = await http.post("/me/analyzed-games", json={"game_id": key, "label": "QA", "depth": 12})
        assert response.is_success
    for char in ("%", "_"):
        result = (await http.get("/me/analyzed-games", params={"q": f"qa {char}"})).json()
        assert [game["game_id"] for game in result["items"]] == [f"id{char}1"]


@pytest.mark.anyio
async def test_locked_expired_review_does_not_block_another_account(client):
    http, sessions = client
    async with sessions.begin() as db:
        first, second = (await db.scalars(select(User).order_by(User.public_id))).all()
        expired = SavedAnalyzedGame(
            user_id=second.id, game_id="expired", label="Old", depth=12,
            expires_at=datetime.now(timezone.utc) - timedelta(days=1),
        )
        db.add(expired)

    async with sessions.begin() as lock, sessions() as reader:
        await lock.execute(select(SavedAnalyzedGame.id).where(SavedAnalyzedGame.id == expired.id).with_for_update())
        await reader.execute(text("SET LOCAL lock_timeout = '500ms'"))
        result = await profile_service.get_my_analyzed_games_handler(
            db=reader, me=first, page=1, page_size=10, q=None, depth=None,
        )
        assert result.total == 0
        http.headers["x-account"] = "second"
        assert (await http.get(f"/me/analyzed-games/{expired.id}")).status_code == 404

    assert (await http.get("/me/analyzed-games")).json() == {"total": 0, "items": []}
    async with sessions() as db:
        assert await db.get(SavedAnalyzedGame, expired.id) is None


@pytest.mark.anyio
async def test_resaving_expired_game_cannot_restore_old_review(client):
    http, sessions = client
    http.headers["x-account"] = "first"
    async with sessions.begin() as db:
        owner = await db.scalar(select(User.id).where(User.public_id == "first"))
        old = SavedAnalyzedGame(
            user_id=owner, game_id="same", label="Old", depth=12, pgn=PGN, summary={"opponent": "Bob"},
            expires_at=datetime.now(timezone.utc) - timedelta(days=1),
        )
        db.add(old)
    saved = await http.post("/me/analyzed-games", json={"game_id": "same", "label": "New", "depth": 12})
    assert saved.json()["label"] == "New" and not saved.json()["has_pgn"]
    assert saved.json()["id"] != str(old.id)
    assert (await http.get(f"/me/analyzed-games/{old.id}")).status_code == 404


@pytest.mark.anyio
async def test_dashboard_index_limits_private_data_to_requested_games_and_latest_depth(client):
    http, sessions = client
    stamp = datetime.now(timezone.utc)
    async with sessions.begin() as db:
        user = await db.scalar(select(User).where(User.public_id == "first"))

        def entry(key, platform="lichess", depth=12, accuracy=0, expired=False):
            return SavedAnalyzedGame(
                user_id=user.id, platform=platform, game_id=key, depth=depth, label="Alice vs Bob",
                analyzed_at=stamp - timedelta(minutes=depth), expires_at=stamp + timedelta(days=-1 if expired else 1),
                summary={"color": "black", "accuracy": accuracy, "review_proof": "private"} if platform else None,
            )

        db.add_all([entry("match"), entry("match", depth=24, accuracy=85), entry("unrequested"),
                    entry("match", "chess.com", 12, 76), entry("gone", expired=True), entry("old", "")])

    async def lookup(ids, **kwargs):
        payload = {"platform": "lichess", "username": "alice", "game_ids": ids, **kwargs}
        return await http.post("/me/review-index", json=payload)

    http.headers["x-account"] = "first"
    ids = ["match", "match", "gone", "old"]
    result = await lookup(ids)
    assert result.headers["cache-control"] == "private, no-store"
    assert result.json() == [{"game_id": "match", "color": "black", "accuracy": 0},
                             {"game_id": "old", "color": None, "accuracy": None}]
    assert (await lookup(["old"], username="Carol")).json() == []
    assert (await lookup(["match"], platform="chess.com")).json()[0]["accuracy"] == 76
    assert (await lookup(["match"] + [str(i) for i in range(100)])).status_code == 200
    for invalid in ([], ["a"] * 102, [""], ["x" * 121]):
        assert (await lookup(invalid)).status_code == 422
    http.headers["x-account"] = "second"
    assert (await lookup(ids)).json() == []


@pytest.mark.anyio
async def test_history_paging_preserves_ties_and_excludes_expired_games(client):
    http, sessions = client
    http.headers["x-account"] = "first"
    owner = (await http.get("/me")).json()["id"]
    stamp = datetime.now(timezone.utc)
    async with sessions.begin() as db:
        account = await db.scalar(select(User).where(User.id == owner))
        db.add_all([
            SavedAnalyzedGame(
                user_id=account.id, game_id=f"match-{i}", label="QA player", depth=12,
                analyzed_at=stamp, expires_at=stamp + timedelta(days=1 if i < 51 else -1),
            )
            for i in range(52)
        ])

    async def fetch(page):
        res = await http.get("/me/analyzed-games", params={"page": page, "page_size": 50, "q": "player"})
        assert res.status_code == 200
        return res.json()

    first, last, empty = [await fetch(page) for page in (1, 2, 3)]
    assert first["total"] == last["total"] == empty["total"] == 51
    assert (len(first["items"]), len(last["items"]), empty["items"]) == (50, 1, [])
    assert {g["game_id"] for g in first["items"] + last["items"]} == {f"match-{i}" for i in range(51)}
    path = f'/me/analyzed-games/{last["items"][0]["id"]}'
    assert (await http.delete(path)).status_code == 204
    assert (await http.delete(path)).status_code == 404
    assert await fetch(2) == {"total": 50, "items": []}


@pytest.mark.anyio
async def test_profile_edit_during_puzzle_generation_changes_the_awarded_side(client, game, monkeypatch):
    http, sessions = client
    http.headers["x-account"] = "first"
    assert (await http.patch("/me/profile", json={"chesscom_username": "Alice"})).status_code == 200
    game.pgn = PGN.replace("2. g4", "(1... d5 {[%clk 0:00:02]} 2. d4) 2. g4")
    payload = {"game_id": game.game_id, "platform": game.platform.value, "pgn": game.pgn,
               "review_proof": sign_review_game(game, "Alice")}
    loop = asyncio.get_running_loop()
    ready, release = asyncio.Event(), Event()

    def paused(*args):
        result = review_metrics(*args)
        loop.call_soon_threadsafe(ready.set)
        assert release.wait(5)
        return result

    monkeypatch.setattr(review_service, "review_metrics", paused)
    saving = asyncio.create_task(http.post("/game/stream", json=payload))
    try:
        await asyncio.wait_for(ready.wait(), 3)
        async with sessions.begin() as db:
            owner = await db.scalar(select(User).where(User.public_id == "first").with_for_update(nowait=True))
            owner.chesscom_username = "Bob"
    finally:
        release.set()
        response = await saving
    assert '"complete"' in response.text
    report = (await http.get("/me/analysis-report")).json()
    assert report["wins"] == 1 and not report["drills"]
    assert [(b["bucket"], b["moves"]) for b in report["clock_buckets"]] == [("30+", 0), ("10-29", 1), ("<10", 0)]
    card, = (await http.get("/me/brilliant-cards")).json()["items"]
    assert card["color"] == "black" and card["san"] == "e5"


@pytest.mark.anyio
async def test_stale_replay_cannot_recreate_or_overwrite_a_deleted_review(client, game):
    http, _ = client
    http.headers["x-account"] = "first"
    payload = {"game_id": game.game_id, "platform": game.platform.value, "pgn": PGN,
               "review_proof": sign_review_game(game, "Alice")}
    path = "/me/analyzed-games"
    assert '"complete"' in (await http.post("/game/stream", json=payload)).text
    original, = (await http.get(path)).json()["items"]
    replay = {**payload, "saved_game_id": original["id"]}
    assert '"complete"' in (await http.post("/game/stream", json=replay)).text
    other = {"x-account": "second"}
    assert '"error"' in (await http.post("/game/stream", json=replay, headers=other)).text
    assert (await http.get(path, headers=other)).json()["total"] == 0
    assert (await http.delete(f'{path}/{original["id"]}')).status_code == 204
    assert '"error"' in (await http.post("/game/stream", json=replay)).text
    assert (await http.get(path)).json()["total"] == 0

    # An explicit new review remains allowed, but the old tab cannot replace it.
    assert '"complete"' in (await http.post("/game/stream", json=payload)).text
    replacement, = (await http.get(path)).json()["items"]
    assert replacement["id"] != original["id"]
    assert '"error"' in (await http.post("/game/stream", json=replay)).text
    assert (await http.get(path)).json()["items"] == [replacement]


@pytest.mark.anyio
async def test_final_cache_is_per_requester_and_cards_survive_depth_changes(client, game):
    http, sessions = client
    http.headers["x-account"] = "first"
    profile_update = await http.patch("/me/profile", json={"country_code": "kr", "chesscom_username": " ALICE ", "lichess_username": "Bob"})
    assert profile_update.json()["chesscom_username"] == "ALICE" and profile_update.json()["country_code"] == "KR"
    payload = {"game_id": game.game_id, "platform": game.platform.value, "pgn": PGN, "review_proof": sign_review_game(game, "Bob")}
    forged = await http.post("/game/stream", json={**payload, "game_id": "other"})
    assert forged.status_code == 422
    first = await http.post("/game/stream", json={**payload, "player": "Bob", "tier": "brilliant"})
    assert '"preview_complete"' in first.text and '"complete"' in first.text
    assert (await http.get("/me/brilliant-cards")).json() == {"total": 0, "items": []}
    report = (await http.get("/me/analysis-report")).json()
    assert report["games"] == 1 and report["losses"] == 1 and report["missed_checks"] == 1
    saved = report["drills"][0]["saved_game_id"]
    detail = (await http.get(f"/me/analyzed-games/{saved}")).json()
    assert detail["pgn"] == PGN and detail["accuracy"] == 51.1 and detail["opponent_accuracy"] == 99.5
    assert detail["highlight_ply"] == 3 and detail["time_control"] == "3+2"
    await http.patch("/me/profile", json={"chesscom_username": None})
    assert (await http.get("/me/analysis-report")).json()["games"] == 0

    http.headers["x-account"] = "second"
    assert (await http.get(f"/me/analyzed-games/{saved}")).status_code == 404
    assert (await http.delete(f"/me/analyzed-games/{saved}")).status_code == 404
    await http.patch("/me/profile", json={"chesscom_username": "bob", "lichess_username": "Bob"})
    cached = await http.post("/game/stream", json=payload)
    assert '"preview_complete"' not in cached.text and '"complete"' in cached.text
    assert (await http.get("/me")).json()["collection_count"] == 1
    await http.post("/game/stream", json={**payload, "stockfish_depth": 18})
    assert (await http.get("/me/analysis-report")).json()["games"] == 1
    assert (await http.get("/me")).json()["collection_count"] == 1
    game.platform = Platform.lichess
    await http.post("/game/stream", json={**payload, "platform": "lichess", "review_proof": sign_review_game(game, "Alice")})
    assert (await http.get("/me")).json()["collection_count"] == 2
    assert (await http.get("/me/analysis-report")).json()["games"] == 2
    assert (await http.get("/me/analysis-report?platform=lichess")).json()["games"] == 1
    legacy = await http.post("/me/analyzed-games", json={"game_id": "made-up", "label": "bookmark", "depth": 12,
                                                          "accuracy": 100, "tier": "brilliant", "pgn": PGN})
    assert legacy.json()["accuracy"] is None and legacy.json()["has_pgn"] is False
    assert (await http.patch("/me/profile", json={"customization": {"quill": "phoenix"}})).status_code == 403
    assert (await http.get("/users/second/brilliant-cards")).status_code == 404
    await http.patch("/me/profile", json={"profile_public": False, "collection_public": True, "customization": {"quill": "lapis"}})
    assert (await http.get("/users/second/brilliant-cards")).status_code == 404
    assert (await http.get("/users/second")).json()["collection_count"] is None
    await http.patch("/me/profile", json={"profile_public": True})
    public = (await http.get("/users/second")).json()
    assert public["collection_count"] == 2 and public["customization"]["quill"] == "lapis"
    assert not {"chesscom_username", "lichess_username", "email", "report"}.intersection(public)
    public_cards = (await http.get("/users/second/brilliant-cards?page_size=1")).json()
    card, = public_cards["items"]
    assert public_cards["total"] == 2 and card["san"] == "e5" and card["color"] == "black"
    other = (await http.get("/users/second/brilliant-cards?page_size=1&page=2")).json()
    assert other["total"] == 2 and other["items"][0]["id"] != card["id"]
    assert (await http.get("/users/second/brilliant-cards?page_size=1&page=3")).json() == {"total": 2, "items": []}
    assert not {"platform", "game_id", "user_id", "player", "opponent", "review_proof"}.intersection(card)
    assert (await http.post("/me/withdraw", json={"reason_code": "privacy_concern"})).status_code == 204
    async with sessions() as db:
        assert await db.scalar(select(func.count()).select_from(BrilliantCard)) == 0
        assert await db.scalar(select(func.count()).select_from(SavedAnalyzedGame)) == 1


@pytest.mark.anyio
async def test_saved_pages_filter_visible_items_before_counting_and_read_the_pgn_only_in_detail(client):
    http, sessions = client
    http.headers["x-account"] = "first"
    async with sessions.begin() as db:
        first = await db.scalar(select(User).where(User.public_id == "first"))
        second = await db.scalar(select(User).where(User.public_id == "second"))
        for i in range(6):
            post = Post(author_id=second.id, public_id=f"p{i}", title=f"Book {i}", is_hidden=i == 4,
                        deleted_at=datetime.now(timezone.utc) if i == 5 else None, paper={"opening": "B_1"})
            db.add(post)
            await db.flush()
            db.add(SavedArticle(user_id=first.id, post_id=post.id))
            db.add(SavedArticle(user_id=first.id if i else second.id, draft={
                "title": f"Draft {i}", "paper": {"opening": "B%1", "ply": 1}, "pgn_text": PGN,
            }))

    async def page(**params):
        response = await http.get("/forum/saved", params={"page_size": 3, **params})
        assert response.status_code == 200
        return response.json()

    pages = [await page(page=i) for i in range(1, 5)]
    assert all((p["total"], p["drafts"], p["bookmarks"]) == (9, 5, 4) for p in pages)
    assert [len(p["items"]) for p in pages] == [3, 3, 3, 0]
    titles = [i["title"] for p in pages for i in p["items"]]
    assert sorted(titles) == [f"Book {i}" for i in range(4)] + [f"Draft {i}" for i in range(1, 6)]
    drafts = await page(kind="draft", page=2)
    assert drafts["total"] == 5 and drafts["bookmarks"] == 4 and len(drafts["items"]) == 2
    item = drafts["items"][0]
    assert "pgn_text" not in item and item["thumbnail_fen"]
    detail = (await http.get(f"/forum/saved/drafts/{item['id']}")).json()
    assert detail["draft"]["pgn_text"] == PGN
    assert (await page(q="b%"))["total"] == 5
    assert (await page(q="B_"))["total"] == 4
    assert (await page(kind="bookmark", q="book 3"))["total"] == 1
    assert (await page(kind="bookmark", q="draft"))["drafts"] == 5
    assert (await page(q="absent")) == {"items": [], "total": 0, "drafts": 0, "bookmarks": 0}
    for params in ({"page": 0}, {"page_size": 51}, {"kind": "private"}):
        assert (await http.get("/forum/saved", params=params)).status_code == 422


@pytest.mark.anyio
async def test_study_filter_paging_and_author_position(client):
    http, sessions = client
    http.headers["x-account"] = "first"
    async with sessions.begin() as db:
        user_id = await db.scalar(select(User.id).where(User.public_id == "first"))
        for category, hidden in [(None, False), (None, True), ("free", False)]:
            db.add(Post(author_id=user_id, public_id=uuid4().hex[:20], title="Study", body="notes", pgn_text=PGN,
                        board_category=category, is_hidden=hidden, paper={"opening": "Bishop attack", "ply": 1}))
    result = (await http.get("/me/posts?forum_only=true&q=bishop")).json()
    item, = result["items"]
    board = chess.Board()
    board.push_san("f3")
    assert result["total"] == 1 and item["thumbnail_fen"] == board.fen()
    assert (await http.get("/me/posts?forum_only=true&q=bishop&page=2")).json() == {"items": [], "total": 1}


@pytest.mark.anyio
async def test_stale_study_edit_cannot_replace_annotations_rename_or_delete(client):
    api, _ = client
    api.headers["x-account"] = "first"
    source = {"title": "Branch", "pgn": "1. e4 e5 *", "path": [0, 0]}
    original = (await api.post("/studies", json=source)).json()
    url = f"/studies/{original['id']}"
    version = {"updated_at": original["updated_at"]}
    edit = {**source, "pgn": "1. e4 e5 (1... c5 {Sicilian}) *", "path": [0, 1]}
    saved = await api.put(url, json=edit, params=version)
    assert saved.status_code == 200
    assert (await api.put(url, json=source, params=version)).status_code == 409
    assert (await api.patch(url, json={"title": "Stale name"}, params=version)).status_code == 409
    assert (await api.delete(url, params=version)).status_code == 409
    assert (await api.delete(url, headers={"x-account": "second"}, params=version)).status_code == 404
    current = (await api.get(url)).json()
    assert current["pgn"] == edit["pgn"] and current["path"] == [0, 1] and current["title"] == "Branch"
    renamed = await api.patch(url, json={"title": "New name"}, params={"updated_at": saved.json()["updated_at"]})
    assert renamed.json()["title"] == "New name"
    assert (await api.delete(url, params={"updated_at": renamed.json()["updated_at"]})).status_code == 204
    assert (await api.get(url)).status_code == 404


@pytest.mark.anyio
async def test_two_editors_cannot_share_publish_or_remove_a_newer_private_revision(client):
    api, _ = client
    api.headers["x-account"] = "first"
    base = "/forum/saved/drafts"
    article = {"title": "Opening", "body": "Original"}
    saved = (await api.post(base, json=article)).json()
    draft_id = saved["id"]
    url = f"{base}/{draft_id}"
    link = (await api.put(f"{url}/share", params={"enabled": True, "draft_updated_at": saved["updated_at"]})).json()
    shared = f"/forum/shared/{link['share_token']}"
    assert (await api.get(shared)).json()["draft"]["body"] == "Original"

    # Both tabs edit the same shared revision. Only the winning update can be used again.
    version = {"draft_updated_at": link["updated_at"]}
    updates = await asyncio.gather(*(
        api.post(base, params={"draft_id": draft_id, **version}, json={**article, "body": text})
        for text in ("White idea", "Black idea")
    ))
    assert sorted(response.status_code for response in updates) == [200, 409]
    winner = next(i for i, response in enumerate(updates) if response.is_success)
    assert (await api.get(shared)).status_code == 404
    assert (await api.put(f"{url}/share", params={"enabled": True, **version})).status_code == 409
    assert (await api.post("/forum/posts", json={**article, "draft_id": draft_id, **version})).status_code == 409
    assert (await api.delete(f"/forum/saved/{draft_id}", params=version)).status_code == 409
    other = {"x-account": "second"}
    assert (await api.put(f"{url}/share", headers=other, params={"enabled": True, **version})).status_code == 404
    current = (await api.get(url)).json()
    assert current["draft"]["body"] == ("White idea", "Black idea")[winner]
    assert current["share_token"] is None and current["updated_at"] == updates[winner].json()["updated_at"]
    publish = {**current["draft"], "draft_id": draft_id, "draft_updated_at": current["updated_at"]}
    assert (await api.post("/forum/posts", json=publish)).status_code == 201
    assert (await api.get(url)).status_code == 404


@pytest.mark.anyio
async def test_concurrent_reactions_are_unique_and_scoped_to_the_reader(client):
    http, sessions = client
    async with sessions.begin() as db:
        post = Post(public_id="reactions", title="Entry", body="Article")
        db.add(post)
    url = f"/forum/posts/{post.id}"
    mark = f"/forum/saved/bookmarks/{post.id}"
    first, second = ({"x-account": name} for name in ("first", "second"))
    likes = await asyncio.gather(*(http.post(f"{url}/like", headers=h) for h in (first, first, second)))
    assert all(r.status_code == 200 for r in likes)
    saved = await asyncio.gather(*(http.post(mark, headers=h) for h in (first, first, second)))
    a, duplicate, b = (r.json()["id"] for r in saved)
    assert a == duplicate and a != b
    for headers, bookmark in ((first, a), (second, b)):
        detail = (await http.get(url, headers=headers)).json()
        assert detail["like_count"] == 2 and detail["liked_by_me"] and detail["bookmark_id"] == bookmark

    removed = await asyncio.gather(*(http.delete(f"{url}/like", headers=first) for _ in range(2)))
    assert [r.status_code for r in removed] == [204, 204]
    assert (await http.delete(f"/forum/saved/{b}", headers=first)).status_code == 404
    removed = await asyncio.gather(*(http.delete(f"/forum/saved/{a}", headers=first) for _ in range(2)))
    assert sorted(r.status_code for r in removed) == [204, 404]
    for headers, liked, bookmark in ((first, False, None), (second, True, b)):
        detail = (await http.get(url, headers=headers)).json()
        assert detail["like_count"] == 1 and detail["liked_by_me"] is liked and detail["bookmark_id"] == bookmark

    async with sessions.begin() as db:
        (await db.get(Post, post.id)).is_hidden = True
    for action in (f"{url}/like", mark):
        assert (await http.post(action, headers=first)).status_code == 404


@pytest.mark.anyio
async def test_manuscript_lists_preserve_diagrams_and_hide_unpublished_bookmarks(client):
    _, sessions = client
    paper = {"opening": "Amar", "ply": 1, "notes": {"1": "First move"}, "variation": "1... e5"}
    async with sessions() as db:
        me = await db.scalar(select(User).where(User.public_id == "first"))
        post = Post(author_id=me.id, public_id="paper", title="Entry", body="Text", pgn_text=PGN, paper=paper)
        db.add_all([post, Post(public_id="plain", title="Plain", paper=None),
                    SavedArticle(user_id=me.id, draft={"title": "Draft", "paper": None})])
        await db.commit()
        bookmark = await saved_articles.bookmark(db, me, post.id)
        assert await saved_articles.bookmark(db, me, post.id) == bookmark
        items = (await saved_articles.list_saved(db, me)).items
        assert len(items) == 2
        draft, = [item for item in items if item.kind == "draft"]
        saved, = [item for item in items if item.kind == "bookmark"]
        assert draft.paper is None and saved.paper.opening == "Amar"
        board = chess.Board()
        board.push_san("f3")
        assert saved.paper.ply == 1 and saved.thumbnail_fen == board.fen()

    async with sessions() as db:
        feed = await forum_read_service.list_forum_posts(
            db=db, me=None, limit=10, cursor=None, sort="new", page=1, q=None,
        )
        entries = {entry.public_id: entry for entry in feed.items}
        assert entries["plain"].paper is None
        assert entries["paper"].thumbnail_fen == saved.thumbnail_fen
        detail = await forum_read_service.get_post_detail(db=db, me=None, post_id="paper")
        assert detail.paper.notes == paper["notes"] and detail.paper.variation == paper["variation"]
        post = await db.get(Post, post.id)
        post.is_hidden = True
        await db.commit()
        assert [item.kind for item in (await saved_articles.list_saved(db, me)).items] == ["draft"]
        with pytest.raises(HTTPException) as error:
            await saved_articles.bookmark(db, me, post.id)
        assert error.value.status_code == 404
