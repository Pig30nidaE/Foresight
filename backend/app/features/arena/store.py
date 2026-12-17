"""PostgreSQL is the queue and the replay log. A match has exactly one writer."""
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncConnection

from app.db.base import Base
from app.shared.services import opening_db

STUDY_MODES = ("paired", "position")
PLAYED_MODES = (*STUDY_MODES, "league")

matches = sa.Table(
    "arena_matches", Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("study_id", sa.Uuid),
    sa.Column("study_index", sa.Integer),
    sa.Column("mode", sa.String(16)),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    sa.Column("status", sa.String(16), nullable=False),
    sa.Column("last_seq", sa.Integer, nullable=False),
    sa.Column("config", JSONB, nullable=False),
    sa.UniqueConstraint("study_id", "study_index", name="uq_arena_study_index"),
    sa.Index("ix_arena_queue", "status", "created_at"),
)
events = sa.Table(
    "arena_events", Base.metadata,
    sa.Column("match_id", sa.Uuid, sa.ForeignKey("arena_matches.id", ondelete="CASCADE"), primary_key=True),
    sa.Column("seq", sa.Integer, primary_key=True),
    sa.Column("type", sa.String(24), nullable=False),
    sa.Column("ply", sa.Integer, nullable=False),
    sa.Column("at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    sa.Column("data", JSONB, nullable=False),
)


def current_names(configs) -> dict[str, str]:
    """Maps each registry ID to the newest one of the same model, wherever it was called.

    Moving a model to another provider gives it a new ID, but its results still belong together.
    Pass the configs oldest first.
    """
    native = {}
    for config in configs:
        for side in ("white", "black"):
            settings = (config.get("model_settings") or {}).get(side) or {}
            native[config[side]] = settings.get("api_model_id", config[side]).replace(":", "-")
    newest = {name: model for model, name in native.items()}
    return {model: newest[name] for model, name in native.items()}


async def enqueue(conn: AsyncConnection, configs: list[dict], mode: str | None = None) -> UUID:
    study_id = uuid4() if mode else None
    rows = [{"id": uuid4(), "study_id": study_id, "study_index": idx if mode else None,
             "mode": mode, "status": "queued", "last_seq": 0, "config": config}
            for idx, config in enumerate(configs)]
    await conn.execute(matches.insert(), rows)
    return study_id or rows[0]["id"]


async def append(conn: AsyncConnection, match_id: UUID, kind: str, ply: int, data: dict):
    values = {"last_seq": matches.c.last_seq + 1}
    if kind == "finished":
        values["status"] = data["status"]
    seq = (await conn.execute(matches.update().where(matches.c.id == match_id,
                    matches.c.status == "running").values(**values).returning(matches.c.last_seq))).scalar_one_or_none()
    if seq is None:
        return False
    await conn.execute(events.insert().values(match_id=match_id, seq=seq, type=kind, ply=ply, data=data))
    return True


async def cancel_match(conn: AsyncConnection, match_id: UUID):
    row = (await conn.execute(
        sa.select(matches.c.status, matches.c.last_seq).where(matches.c.id == match_id).with_for_update()
    )).one_or_none()
    if row is None:
        return None, False
    if row.status not in ("queued", "running"):
        return row.status, False
    seq = row.last_seq + 1
    await conn.execute(matches.update().where(matches.c.id == match_id).values(status="interrupted", last_seq=seq))
    await conn.execute(events.insert().values(
        match_id=match_id, seq=seq, type="finished", ply=0,
        data={"status": "interrupted", "result": "*", "reason": "operator_cancelled"},
    ))
    return "interrupted", True


def envelope(row):
    event = {"seq": row.seq, "type": row.type, "ply": row.ply, "at": row.at.isoformat(), "data": row.data}
    if row.type == "move" and row.data.get("fen"):
        label = opening_db.opening_label(row.data["fen"])
        if label:
            event["opening"] = label
    return event


async def snapshots(conn: AsyncConnection, key: UUID, *, study=False) -> tuple[str | None, list[dict]]:
    condition = (sa.and_(matches.c.study_id == key, matches.c.mode.in_(STUDY_MODES))
                 if study else matches.c.id == key)
    rows = (await conn.execute(sa.select(matches).where(condition).order_by(matches.c.study_index))).all()
    if not rows:
        return None, []
    games = {r.id: {**r.config, "id": str(r.id), "status": r.status, "events": []} for r in rows}
    # A move may have committed between the header query and the log query.
    # Respect each header's cursor so a snapshot never straddles transactions.
    cursors = {r.id: r.last_seq for r in rows}
    result = await conn.execute(sa.select(events).where(events.c.match_id.in_(games)).order_by(events.c.match_id, events.c.seq))
    for row in result:
        if row.seq <= cursors[row.match_id]:
            games[row.match_id]["events"].append(envelope(row))
    return rows[0].mode, list(games.values())


async def list_matches(conn: AsyncConnection, *, limit: int, offset: int, active: bool = False, status: str | None = None):
    # "finished" is always a match's last event, so this is a primary key lookup.
    ended_at = (sa.select(events.c.at)
                .where(events.c.match_id == matches.c.id, events.c.seq == matches.c.last_seq,
                       events.c.type == "finished").scalar_subquery())
    query = sa.select(
        matches.c.id, matches.c.status, matches.c.created_at, matches.c.mode,
        matches.c.study_index, ended_at.label("ended_at"),
        matches.c.config["white"].as_string().label("white"),
        matches.c.config["black"].as_string().label("black"),
        matches.c.config["settings"]["time_control"].label("time_control"),
        matches.c.config["settings"]["benchmark"].as_string().label("benchmark"),
        matches.c.config["settings"]["prompt_variant"].as_string().label("prompt_variant"),
        matches.c.config["settings"]["public_analysis"].as_boolean().label("public_analysis"),
    )
    active_only = status == "active" or (status is None and active)
    if active_only:
        query = query.where(matches.c.status.in_(("queued", "running")))
    elif status is not None and status != "all":
        query = query.where(matches.c.status == status)

    def ordering(columns, ended):
        # Unfinished matches first, then the most recently finished. A league's
        # matches share created_at, so their own order breaks the tie.
        # A burst of newly queued studies must not push live boards off page one.
        first = [(columns.status == "running").desc()] if active_only else []
        return [*first, ended.desc().nulls_first(), columns.created_at.desc(),
                columns.study_index, columns.id.desc()]

    selected = query.order_by(*ordering(matches.c, ended_at)).offset(offset).limit(limit + 1).subquery()
    result = (
        sa.select(events.c.data["result"].as_string())
        .where(events.c.match_id == selected.c.id, events.c.type == "finished")
        .order_by(events.c.seq.desc())
        .limit(1)
        .scalar_subquery()
    )
    reason = (
        sa.select(events.c.data["reason"].as_string())
        .where(events.c.match_id == selected.c.id, events.c.type == "finished")
        .order_by(events.c.seq.desc())
        .limit(1)
        .scalar_subquery()
    )
    rows = (await conn.execute(
        sa.select(selected, result.label("result"), reason.label("reason"))
        .order_by(*ordering(selected.c, selected.c.ended_at))
    )).all()
    return {
        "matches": [
            {"id": str(row.id), "white": row.white, "black": row.black, "status": row.status,
             "created_at": row.created_at.isoformat(), "result": row.result, "mode": row.mode,
             "time_control": row.time_control, **({"benchmark": row.benchmark} if row.benchmark else {}),
             **({"prompt_variant": row.prompt_variant} if row.prompt_variant else {}),
             **({"public_analysis": row.public_analysis} if row.public_analysis is not None else {}),
             **({"reason": row.reason} if row.reason is not None else {})}
            for row in rows[:limit]
        ],
        "has_more": len(rows) > limit,
    }


async def page(conn: AsyncConnection, key: UUID, after: int):
    query = sa.select(events).where(events.c.match_id == key, events.c.seq > after).order_by(events.c.seq).limit(128)
    return [envelope(row) for row in await conn.execute(query)]
