"""Plays the operator's leagues: pairs the registered teams until every pairing is done.

Games are queued one at a time per team, never all at once, so teams can join or
leave a league that is already under way. Each day starts its share of the games
left in the league's period. All state is in the database: the
worker can stop at any moment and carry on later.
"""
import asyncio
from collections import Counter
from datetime import datetime, timedelta, timezone
import logging
from uuid import UUID, uuid4

import chess
from fastapi import HTTPException
import sqlalchemy as sa

from app.db.session import engine
from . import intake, recovery, registry
from .league import LeagueInput, MODE, current, leagues, next_opening, remaining, resolve_openings, schedule, today
from .opening_pool import OpeningPoolUnavailable
from .play import MAX_CALLS, PROMPT_VERSION
from .store import events, matches

logger = logging.getLogger(__name__)
TICK = 10
# The connection failed, not the model: continue the game by itself.
_LOST = ("provider_timeout", "provider_stream_interrupted", "provider_unavailable", "provider_rate_limit")
MAX_RESUMES = 5  # on the same move, so a broken provider cannot keep costing money
_FIRST_WAIT = timedelta(seconds=30)  # doubles with each attempt
_HOSTS = ("api.openai.com", "ollama.com")


async def _online() -> bool:
    for host in _HOSTS:
        try:
            async with asyncio.timeout(5):
                _, writer = await asyncio.open_connection(host, 443)
            writer.close()
            return True
        except (OSError, TimeoutError):
            continue
    return False


async def _stop(conn, row) -> dict:
    """Why a game was interrupted, which team it waits for, and when it continues by itself."""
    config, plies, resumes, reason, at = row.config, len(row.config["moves"]), 0, None, None
    log = await conn.execute(sa.select(events.c.type, events.c.data["reason"].astext.label("reason"), events.c.at)
                             .where(events.c.match_id == row.id, events.c.type.in_(("move", "resumed", "finished")))
                             .order_by(events.c.seq))
    for event in log:
        if event.type == "move":
            plies, resumes = plies + 1, 0
        elif event.type == "resumed":
            resumes += event.reason in _LOST
        else:
            reason, at = event.reason, event.at
    resumable = config["settings"].get("prompt_version") == PROMPT_VERSION
    retry_at = (at + _FIRST_WAIT * 2 ** resumes if resumable and at and reason in _LOST and resumes < MAX_RESUMES
                else None)
    white_first = chess.Board(config["start_fen"]).turn == chess.WHITE
    side = "white" if white_first == (plies % 2 == 0) else "black"
    # A team whose provider keeps failing plays no other game until the operator has looked at it.
    held = config[side] if resumable and retry_at is None and reason != "operator_cancelled" else None
    return {"row": row, "reason": reason, "retry_at": retry_at, "held": held, "resumable": resumable}


async def _inspect(conn, league) -> dict:
    rows = (await conn.execute(sa.select(matches).where(matches.c.study_id == league.id, matches.c.mode == MODE)
                               .order_by(matches.c.study_index))).all()
    played = current(rows)
    return {"rows": rows, "played": played, "left": remaining(league.models, league.games_per_pair, played),
            "stops": [await _stop(conn, row) for row in played if row.status == "interrupted"]}


async def _insert(conn, league, rows, game, replaces=None):
    """The caller holds the league's row lock, so the next index is free."""
    await intake.prepare(conn, [game], benchmark=league.benchmark, mode=MODE)
    if replaces:
        game["replaces"] = str(replaces)
    index = 1 + max((row.study_index for row in rows), default=-1)
    stmt = matches.insert().values(id=uuid4(), study_id=league.id, study_index=index, mode=MODE, status="queued",
                                   last_seq=0, config=game).returning(matches)
    rows.append((await conn.execute(stmt)).one())


async def advance(conn, online=_online) -> None:
    """One step of every running league: continue lost games, then start games for the free teams."""
    running = (await conn.execute(sa.select(leagues).where(leagues.c.status == "running")
                                  .order_by(leagues.c.started_at).with_for_update())).all()
    if not running:
        return
    busy = {row.config[side] for row in
            await conn.execute(sa.select(matches.c.config).where(matches.c.status.in_(("queued", "running"))))
            for side in ("white", "black")}
    enabled = {model["id"] for model in await registry.model_catalog(conn) if model["enabled"]}
    now, connected = datetime.now(timezone.utc), None
    for league in running:
        state = await _inspect(conn, league)
        due = []
        for stop in state["stops"]:
            if stop["held"]:
                busy.add(stop["held"])
            if stop["retry_at"]:
                busy |= {stop["row"].config["white"], stop["row"].config["black"]}
                if stop["retry_at"] <= now:
                    due.append(stop["row"])
        # Teams with the most games left go first, so nobody is left playing alone at the end.
        load = {model: sum(model in pair for pair in state["left"]) for model in league.models}
        day = today(league)
        plan = next((item for item in schedule(league, state["rows"], len(state["left"]), day)
                     if item["date"] == day.isoformat()), {"games": 0, "started": 0})
        allowed = plan["games"] - plan["started"]
        ready = []
        for pair in sorted(state["left"], key=lambda pair: -load[pair[0]] - load[pair[1]]):
            if len(ready) >= allowed:
                break
            if enabled.issuperset(pair) and busy.isdisjoint(pair):
                busy |= set(pair)
                ready.append(pair)
        if not due and not ready:
            continue
        if connected is None:
            connected = await online()
        if not connected:
            return
        for row in due:
            try:
                await recovery.resume(conn, row.id)
            except recovery.CannotResume as exc:
                logger.warning("Arena match %s cannot be continued: %s", row.id, exc)
        for white, black in ready:
            used = Counter(row.config["opening_draw"]["name"] for row in current(state["rows"]) if row.config.get("opening_draw"))
            opening = await asyncio.to_thread(next_opening, used, league.openings)
            await _insert(conn, league, state["rows"],
                          {"white": white, "black": black, "start_fen": chess.STARTING_FEN, **opening,
                           "max_calls": MAX_CALLS, "prompt_variant": "visual"})


async def run() -> None:
    while True:
        try:
            async with engine.begin() as conn:
                await advance(conn)
        except Exception:
            logger.exception("Arena leagues could not advance")
        await asyncio.sleep(TICK)


async def _locked(conn, key: UUID):
    league = (await conn.execute(sa.select(leagues).where(leagues.c.id == key).with_for_update())).one_or_none()
    if league is None:
        raise HTTPException(404, "리그를 찾을 수 없습니다.")
    return league


async def view(conn, league) -> dict:
    """What the operator sees of a league."""
    state = await _inspect(conn, league)
    statuses = [row.status for row in state["played"]]
    return {"id": str(league.id), "name": league.name, "models": league.models, "games_per_pair": league.games_per_pair,
            "benchmark": league.benchmark, "starts_on": league.starts_on.isoformat(), "ends_on": league.ends_on.isoformat(),
            "starts_at": f"{league.starts_at:%H:%M}",
            "openings": [item["name"] for item in league.openings],
            "schedule": schedule(league, state["rows"], len(state["left"]), today(league)), "status": league.status, "created_at": league.created_at.isoformat(),
            "started_at": league.started_at.isoformat() if league.started_at else None,
            "remaining": len(state["left"]), "running": statuses.count("running"), "queued": statuses.count("queued"),
            "finished": sum(status in ("completed", "limit") for status in statuses),
            "stopped": [{"id": str(stop["row"].id), "white": stop["row"].config["white"],
                         "black": stop["row"].config["black"], "reason": stop["reason"], "held": stop["held"],
                         "resumable": stop["resumable"],
                         "retry_at": stop["retry_at"].isoformat() if stop["retry_at"] else None}
                        for stop in state["stops"]]}


async def listing(conn) -> list[dict]:
    rows = (await conn.execute(sa.select(leagues).order_by(leagues.c.created_at.desc()))).all()
    return [await view(conn, league) for league in rows]


async def _check_teams(conn, models):
    known = set((await conn.execute(sa.select(registry.registry.c.id).where(registry.registry.c.id.in_(models)))).scalars())
    if len(known) != len(models):
        raise HTTPException(422, "등록되지 않은 모델입니다.")


async def _values(conn, body: LeagueInput, stored=()) -> dict:
    await _check_teams(conn, body.models)
    try:
        openings = await asyncio.to_thread(resolve_openings, body.openings, stored)
    except KeyError:
        raise HTTPException(422, "고를 수 없는 오프닝입니다.") from None
    except OpeningPoolUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    return {**body.model_dump(), "openings": openings}


async def create(conn, body: LeagueInput) -> dict:
    stmt = leagues.insert().values(id=uuid4(), status="draft", **await _values(conn, body)).returning(leagues)
    return await view(conn, (await conn.execute(stmt)).one())


async def _drop_unstarted(conn, key: UUID, keep: list[str] | None = None):
    """Take back games that no worker has picked up. With `keep`, only those of teams not in it."""
    rows = [matches.c.study_id == key, matches.c.status == "queued", matches.c.last_seq == 0]
    if keep is not None:
        rows.append(sa.or_(*(matches.c.config[side].astext.not_in(keep) for side in ("white", "black"))))
    await conn.execute(matches.delete().where(*rows))


async def update(conn, key: UUID, body: LeagueInput) -> dict:
    league = await _locked(conn, key)
    values = await _values(conn, body, league.openings)
    if body.benchmark != league.benchmark and league.started_at:
        raise HTTPException(409, "이미 시작한 리그의 시간 방식은 바꿀 수 없습니다.")
    await _drop_unstarted(conn, key, body.models)
    stmt = leagues.update().where(leagues.c.id == key).values(**values).returning(leagues)
    return await view(conn, (await conn.execute(stmt)).one())


async def set_status(conn, key: UUID, status: str) -> dict:
    """Pausing lets the running games finish and starts no more."""
    league = await _locked(conn, key)
    values = {"status": status}
    if status == "running" and league.started_at is None:
        values["started_at"] = sa.func.now()
    if status == "paused":
        if league.status == "draft":
            raise HTTPException(409, "아직 시작하지 않은 리그입니다.")
        await _drop_unstarted(conn, key)
    stmt = leagues.update().where(leagues.c.id == key).values(**values).returning(leagues)
    return await view(conn, (await conn.execute(stmt)).one())


async def _stopped_match(conn, key: UUID, match: UUID):
    league = await _locked(conn, key)
    state = await _inspect(conn, league)
    row = next((stop["row"] for stop in state["stops"] if stop["row"].id == match), None)
    if row is None:
        raise HTTPException(404, "이 리그에 중단된 경기가 없습니다.")
    return league, state["rows"], row


async def resume(conn, key: UUID, match: UUID) -> dict:
    league, _, _ = await _stopped_match(conn, key, match)
    try:
        await recovery.resume(conn, match)
    except recovery.CannotResume as exc:
        raise HTTPException(409, str(exc)) from None
    return await view(conn, league)


async def replay(conn, key: UUID, match: UUID) -> dict:
    """Play an interrupted game again from its opening, with today's prompt and model settings."""
    league, rows, row = await _stopped_match(conn, key, match)
    kept = {name: row.config[name] for name in ("white", "black", "start_fen", "moves", "opening_draw", "max_calls")
            if name in row.config}
    await _insert(conn, league, rows, {**kept, "prompt_variant": row.config["settings"]["prompt_variant"]}, replaces=row.id)
    return await view(conn, league)
