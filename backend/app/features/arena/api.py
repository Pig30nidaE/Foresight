import asyncio
import json
import os
import secrets
from time import monotonic
from typing import Literal
from uuid import UUID

import chess
import sqlalchemy as sa
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field, model_validator

from app.db import session
from app.shared.services import opening_db
from . import intake, league, league_runner, management, records, recovery, registry, store, usage
from .comparison import Opening, StudyRequest, build_games, summarize
from .opening_pool import OpeningPoolUnavailable, draw_opening
from .play import Benchmark, DEFAULT_VARIANT, MAX_CALLS, MATCH_SETTINGS, PromptVariant
from .provider_catalog import ProviderCatalogError, discover_models, provider_catalog
from .provider_policy import Provider
from .review import REVIEW_SETTINGS
from .worker import match_concurrency

router = APIRouter()
_LOOPBACK = {"localhost", "127.0.0.1", "::1"}


class MatchRequest(Opening):
    model_config = {"extra": "forbid"}

    benchmark: Benchmark = "timed"
    prompt_variant: PromptVariant = DEFAULT_VARIANT
    white: str = Field(default="gpt-6.1-terra", max_length=100)
    black: str = Field(default="gpt-6-luna", max_length=100)
    max_calls: int = Field(default=MAX_CALLS, ge=1, le=MAX_CALLS)
    opening_source: Literal["popular_top30"] | None = None

    @model_validator(mode="before")
    @classmethod
    def opening_selection(cls, value):
        if isinstance(value, dict):
            if "moves" in value or "start_fen" in value:
                if value.get("opening_source") is not None:
                    raise ValueError("Omit moves and start_fen when drawing an opening")
            elif "opening_source" not in value:
                return {**value, "opening_source": "popular_top30"}
        return value


def _can_start(request: Request) -> bool:
    # Operator credentials are for server-to-server use. Local Compose publishes
    # *both* ports only on loopback; Host + Origin also reject DNS rebinding/CSRF.
    operator = os.getenv("ARENA_OPERATOR_TOKEN")
    if operator:
        return secrets.compare_digest(request.headers.get("authorization", "").encode(), f"Bearer {operator}".encode())
    if os.getenv("ARENA_LOCAL_CONTROL") != "1" or request.url.hostname not in _LOOPBACK:
        return False
    origin = request.headers.get("origin")
    if not origin:
        return True  # local CLI, or a same-origin request
    frontend_port = os.getenv("ARENA_LOCAL_FRONTEND_PORT", "3000")
    return origin in {f"http://{h}:{frontend_port}" for h in ("localhost", "127.0.0.1", "[::1]")} or (
        origin == str(request.base_url).rstrip("/")
    )


def _creation(request: Request):
    if not _can_start(request):
        raise HTTPException(403, "경기를 시작할 권한이 없습니다. 관전은 가능합니다.")
    if request.headers.get("content-type", "").partition(";")[0].strip().lower() != "application/json":
        raise HTTPException(415, "application/json 요청이 필요합니다.")


def _db():
    if session.engine is None:
        raise HTTPException(503, "경기 저장소가 연결되지 않았습니다. DATABASE_URL을 확인하세요.")
    return session.engine


@router.get("/config")
async def config(request: Request):
    async with _db().connect() as conn:
        models = await registry.model_catalog(conn)
    return {"models": models, "start_allowed": _can_start(request), "max_calls": MAX_CALLS,
            "settings": MATCH_SETTINGS, "review": REVIEW_SETTINGS, "match_concurrency": match_concurrency()}


def _admin(request: Request):
    token = os.getenv("ARENA_ADMIN_TOKEN", "")
    if os.getenv("ARENA_LOCAL_ADMIN") != "1" or len(token) < 32:
        raise HTTPException(404, "Not Found")
    if not secrets.compare_digest(request.headers.get("authorization", "").encode(), f"Bearer {token}".encode()):
        raise HTTPException(401, "Unauthorized")


@router.get("/admin/models", dependencies=[Depends(_admin)])
@router.get("/models")
async def list_models():
    async with _db().connect() as conn:
        overrides = await management.get_profiles(conn)
        models = await registry.model_catalog(conn)
    return {"models": [{**model, **(overrides.get(model["id"]) or registry.default_profile(model))}
                       for model in models]}


@router.get("/admin/rules", dependencies=[Depends(_admin)])
@router.get("/rules")
async def get_rules():
    async with _db().connect() as conn:
        return await management.get_rules(conn)


@router.get("/schedules")
async def get_schedules(limit: int = Query(40, ge=1, le=100), offset: int = Query(0, ge=0)):
    async with _db().connect() as conn:
        return await management.list_schedules(conn, limit, offset, include_drafts=False)


@router.get("/admin/providers", dependencies=[Depends(_admin)])
async def admin_providers(response: Response):
    response.headers["Cache-Control"] = "no-store"
    return {"providers": provider_catalog()}


@router.get("/admin/providers/{provider}/models", dependencies=[Depends(_admin)])
async def admin_provider_models(provider: str, response: Response):
    try:
        models = await discover_models(provider)
    except ProviderCatalogError as exc:
        raise HTTPException(exc.status, str(exc), headers={"Cache-Control": "no-store"}) from exc
    response.headers["Cache-Control"] = "no-store"
    return {"models": models}


@router.get("/admin/usage", dependencies=[Depends(_admin)])
async def admin_usage(response: Response, period: usage.Period = "30d"):
    response.headers["Cache-Control"] = "no-store"
    async with _db().connect() as conn:
        result = await usage.overview(conn, period)
    return {**result, "ollama": await usage.ollama_account(period)}


@router.put("/admin/credits/{provider}", dependencies=[Depends(_admin)])
async def put_credit(provider: Provider, body: usage.CreditInput):
    async with _db().begin() as conn:
        await usage.put_credit(conn, provider, body)
    return {"provider": provider}


@router.put("/admin/models/{model_id}", dependencies=[Depends(_admin)])
async def update_model(model_id: str, body: management.ProfileInput):
    async with _db().begin() as conn:
        row = (await conn.execute(sa.select(registry.registry).where(registry.registry.c.id == model_id))).mappings().first()
        if row is None:
            raise HTTPException(404, "등록되지 않은 모델입니다.")
        await management.put_profile(conn, model_id, body)
    return {**registry.effective(row), **body.model_dump(mode="json")}


@router.post("/admin/models", status_code=201, dependencies=[Depends(_admin)])
async def register_model(body: registry.ModelRegistrationInput):
    async with _db().begin() as conn:
        model = await registry.register(conn, body)
        if model is None:
            raise HTTPException(409, "이미 등록된 제공자·모델입니다.")
        profiles = await management.get_profiles(conn)
        return {**model, **(profiles.get(model["id"]) or registry.default_profile(model))}


@router.put("/admin/models/{model_id}/runtime", dependencies=[Depends(_admin)])
async def update_model_runtime(model_id: str, body: registry.RuntimeInput):
    async with _db().begin() as conn:
        try:
            model = await registry.update_runtime(conn, model_id, body)
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        if model is None:
            raise HTTPException(404, "등록되지 않은 모델입니다.")
        profiles = await management.get_profiles(conn)
        return {**model, **(profiles.get(model_id) or registry.default_profile(model))}


@router.put("/admin/models/{model_id}/activation", dependencies=[Depends(_admin)])
async def set_model_activation(model_id: str, body: registry.ActivationInput):
    async with _db().begin() as conn:
        try:
            model = await registry.set_activation(conn, model_id, body.active)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        if model is None:
            raise HTTPException(404, "등록되지 않은 모델입니다.")
        profile = await conn.scalar(sa.select(management.profiles.c.content).where(management.profiles.c.model_id == model_id))
        return {**model, **(profile or registry.default_profile(model))}


@router.put("/admin/rules", dependencies=[Depends(_admin)])
async def update_rules(body: management.RulesInput):
    async with _db().begin() as conn:
        await management.put_rules(conn, body)
    return body.model_dump(mode="json")


@router.get("/admin/schedules", dependencies=[Depends(_admin)])
async def admin_schedules(limit: int = Query(40, ge=1, le=100), offset: int = Query(0, ge=0)):
    async with _db().connect() as conn:
        return await management.list_schedules(conn, limit, offset, include_drafts=True)


@router.post("/admin/schedules", status_code=201, dependencies=[Depends(_admin)])
async def create_schedule(body: management.ScheduleInput):
    async with _db().begin() as conn:
        return await management.create_schedule(conn, body)


@router.put("/admin/schedules/{key}", dependencies=[Depends(_admin)])
async def update_schedule(key: UUID, body: management.ScheduleInput):
    async with _db().begin() as conn:
        row = await management.update_schedule(conn, key, body)
    if row is None:
        raise HTTPException(404, "일정을 찾을 수 없습니다.")
    return row


async def _enqueue(configs, *, benchmark: Benchmark, mode=None):
    async with _db().begin() as conn:
        await intake.prepare(conn, configs, benchmark=benchmark, mode=mode)
        key = await store.enqueue(conn, configs, mode)
    return {"id": key}


@router.get("/matches")
async def list_matches(limit: int = Query(40, ge=1, le=100), offset: int = Query(0, ge=0),
                       active: bool = False):
    async with _db().connect() as conn:
        return await store.list_matches(conn, limit=limit, offset=offset, active=active)


@router.get("/matches/boards")
async def list_boards():
    """Running and just finished matches with their positions and clocks, for watching several at once."""
    async with _db().connect() as conn:
        return {"matches": await league.live_boards(conn)}


@router.get("/admin/matches", dependencies=[Depends(_admin)])
async def admin_matches(
    status: Literal["all", "active", "queued", "running", "completed", "interrupted", "limit"] = "all",
    limit: int = Query(40, ge=1, le=100), offset: int = Query(0, ge=0),
):
    async with _db().connect() as conn:
        return await store.list_matches(conn, limit=limit, offset=offset, active=status == "active",
                                        status=None if status in ("all", "active") else status)


@router.post("/admin/matches/{key}/cancel", dependencies=[Depends(_admin)])
async def cancel_match(key: UUID):
    async with _db().begin() as conn:
        status, changed = await store.cancel_match(conn, key)
    if status is None:
        raise HTTPException(404, "경기를 찾을 수 없습니다.")
    if not changed:
        raise HTTPException(409, "이미 종료된 대국은 중단할 수 없습니다.")
    return {"status": status}


@router.post("/matches", status_code=201, dependencies=[Depends(_creation)])
async def create_match(body: MatchRequest):
    game = body.model_dump(exclude={"benchmark", "opening_source"})
    if body.opening_source:
        try:
            game["moves"], game["opening_draw"] = draw_opening()
        except OpeningPoolUnavailable as exc:
            raise HTTPException(503, str(exc)) from exc
    return await _enqueue([game], benchmark=body.benchmark)


@router.post("/matches/{key}/resume", dependencies=[Depends(_creation)])
async def resume_match(key: UUID):
    """Continue an interrupted match from its last recorded position and clocks."""
    try:
        async with _db().begin() as conn:
            await recovery.resume(conn, key)
    except LookupError:
        raise HTTPException(404, "경기를 찾을 수 없습니다.") from None
    except recovery.CannotResume as exc:
        raise HTTPException(409, str(exc)) from None
    return {"id": key}


@router.post("/studies", status_code=201, dependencies=[Depends(_creation)])
async def create_study(body: StudyRequest):
    try:
        games = build_games(body)
    except OpeningPoolUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    return await _enqueue(games, benchmark=body.benchmark, mode=body.mode)


class LeagueStatus(BaseModel):
    model_config = {"extra": "forbid"}

    status: Literal["running", "paused"]


@router.get("/admin/leagues", dependencies=[Depends(_admin)])
async def admin_leagues():
    async with _db().connect() as conn:
        return {"leagues": await league_runner.listing(conn)}


@router.get("/admin/openings", dependencies=[Depends(_admin)])
def admin_openings():
    try:
        return {"openings": league.opening_choices()}
    except OpeningPoolUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc


@router.post("/admin/leagues", status_code=201, dependencies=[Depends(_admin)])
async def register_league(body: league.LeagueInput):
    async with _db().begin() as conn:
        return await league_runner.create(conn, body)


@router.put("/admin/leagues/{key}", dependencies=[Depends(_admin)])
async def update_league(key: UUID, body: league.LeagueInput):
    async with _db().begin() as conn:
        return await league_runner.update(conn, key, body)


@router.put("/admin/leagues/{key}/status", dependencies=[Depends(_admin)])
async def set_league_status(key: UUID, body: LeagueStatus):
    """Starting a league lets the worker play its paid games until no pairing is left."""
    async with _db().begin() as conn:
        return await league_runner.set_status(conn, key, body.status)


@router.post("/admin/leagues/{key}/matches/{match}/{action}", dependencies=[Depends(_admin)])
async def continue_league_match(key: UUID, match: UUID, action: Literal["resume", "replay"]):
    async with _db().begin() as conn:
        return await getattr(league_runner, action)(conn, key, match)


@router.get("/records")
async def list_records(clock: records.Clock = "all"):
    async with _db().connect() as conn:
        return {"models": records.overview(await records.load(conn, clock))}


@router.get("/records/{model_id}")
async def get_record(model_id: str, clock: records.Clock = "all"):
    async with _db().connect() as conn:
        return records.detail(await records.load(conn, clock), model_id)


@router.get("/leagues")
async def list_leagues():
    async with _db().connect() as conn:
        return {"leagues": await league.history(conn)}


@router.get("/leagues/latest")
async def latest_league():
    async with _db().connect() as conn:
        return {"league": await league.snapshot(conn)}


@router.get("/leagues/{key}")
async def get_league(key: UUID):
    async with _db().connect() as conn:
        found = await league.snapshot(conn, key)
    if found is None:
        raise HTTPException(404, "리그를 찾을 수 없습니다.")
    return {"league": found}


@router.get("/matches/{key}")
async def get_match(key: UUID):
    async with _db().connect() as conn:
        _, games = await store.snapshots(conn, key)
    if not games:
        raise HTTPException(404, "경기를 찾을 수 없습니다.")
    game = games[0]
    if game.get("start_fen"):
        board = chess.Board(game["start_fen"])
        labels = [opening_db.opening_label(board.epd(), starting_position=True)]
        for uci in game.get("moves", ()):
            board.push_uci(uci)
            labels.append(opening_db.opening_label(board.epd()))
        game["opening_positions"] = labels
    return game


@router.get("/studies/{key}")
async def get_study(key: UUID):
    async with _db().connect() as conn:
        mode, games = await store.snapshots(conn, key, study=True)
    if not games or mode == league.MODE:
        raise HTTPException(404, "비교 실험을 찾을 수 없습니다.")
    return {"id": key, "mode": mode, "matches": games, "stats": summarize(mode, games)}


@router.get("/matches/{key}/stream")
async def watch(key: UUID, after: int = Query(0, ge=0), last_event_id: int = Header(0, ge=0)):
    cursor = max(after, last_event_id)
    db = _db()
    async with db.connect() as conn:
        state = (await conn.execute(sa.select(store.matches.c.status, store.matches.c.last_seq)
                                    .where(store.matches.c.id == key))).one_or_none()
    if not state:
        raise HTTPException(404, "경기를 찾을 수 없습니다.")
    if cursor > state.last_seq:
        raise HTTPException(400, "경기 기록보다 앞선 커서입니다.")
    if cursor == state.last_seq and state.status not in ("queued", "running"):
        return Response(status_code=204)  # EventSource must not reconnect

    async def stream():
        seq, heartbeat = cursor, monotonic()
        while True:
            async with db.connect() as conn:
                batch = await store.page(conn, key, seq)
            for event in batch:
                seq = event["seq"]
                yield f"id: {seq}\ndata: {json.dumps(event, ensure_ascii=False, separators=(',', ':'))}\n\n"
                if event["type"] == "finished":
                    return
            if not batch:
                if monotonic() - heartbeat >= 10:
                    yield ": keep-alive\n\n"
                    heartbeat = monotonic()
                await asyncio.sleep(.3)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store, no-transform", "X-Accel-Buffering": "no"})
