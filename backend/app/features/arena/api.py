import asyncio
import json
import os
import secrets
from time import monotonic
from uuid import UUID

import chess
import sqlalchemy as sa
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from fastapi.responses import StreamingResponse
from pydantic import Field

from app.db import session
from . import store
from .comparison import Opening, StudyRequest, build_games, summarize
from .opening_pool import OpeningPoolUnavailable
from .play import MAX_CALLS, MATCH_SETTINGS
from .providers import model_catalog
from .review import REVIEW_SETTINGS

router = APIRouter()
_LOOPBACK = {"localhost", "127.0.0.1", "::1"}


class MatchRequest(Opening):
    white: str = Field(default="gpt-6.1-terra", max_length=100)
    black: str = Field(default="gpt-6-luna", max_length=100)
    max_calls: int = Field(default=4, ge=1, le=MAX_CALLS)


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
    return origin in {f"http://{h}:3000" for h in ("localhost", "127.0.0.1", "[::1]")} or (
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
    return {"models": model_catalog(), "start_allowed": _can_start(request), "max_calls": MAX_CALLS,
            "settings": MATCH_SETTINGS, "review": REVIEW_SETTINGS}


async def _enqueue(white, black, configs, *, mode=None):
    catalog = {m["id"]: m for m in model_catalog()}
    for name in (white, black):
        if name not in catalog:
            raise HTTPException(422, "등록되지 않은 모델입니다.")
        if not catalog[name]["enabled"]:
            raise HTTPException(409, catalog[name]["reason"])
    for game in configs:
        game.update(start_fen=game.get("start_fen") or chess.STARTING_FEN,
                    settings={**MATCH_SETTINGS, "max_calls": game["max_calls"], "review": REVIEW_SETTINGS})
    async with _db().begin() as conn:
        if await conn.scalar(sa.text("SHOW server_encoding")) != "UTF8":
            raise HTTPException(503, "공개 요약을 저장하려면 UTF8 PostgreSQL 데이터베이스가 필요합니다.")
        key = await store.enqueue(conn, configs, mode)
    return {"id": key}


@router.post("/matches", status_code=201, dependencies=[Depends(_creation)])
async def create_match(body: MatchRequest):
    return await _enqueue(body.white, body.black, [body.model_dump()])


@router.post("/studies", status_code=201, dependencies=[Depends(_creation)])
async def create_study(body: StudyRequest):
    try:
        games = build_games(body)
    except OpeningPoolUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    return await _enqueue(body.white, body.black, games, mode=body.mode)


@router.get("/matches/{key}")
async def get_match(key: UUID):
    async with _db().connect() as conn:
        _, games = await store.snapshots(conn, key)
    if not games:
        raise HTTPException(404, "경기를 찾을 수 없습니다.")
    return games[0]


@router.get("/studies/{key}")
async def get_study(key: UUID):
    async with _db().connect() as conn:
        mode, games = await store.snapshots(conn, key, study=True)
    if not games:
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
