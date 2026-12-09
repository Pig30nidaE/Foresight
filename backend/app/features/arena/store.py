"""PostgreSQL is the queue and the replay log. A match has exactly one writer."""
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncConnection

from app.db.base import Base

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
                    matches.c.status == "running").values(**values).returning(matches.c.last_seq))).scalar_one()
    await conn.execute(events.insert().values(match_id=match_id, seq=seq, type=kind, ply=ply, data=data))


def envelope(row):
    return {"seq": row.seq, "type": row.type, "ply": row.ply, "at": row.at.isoformat(), "data": row.data}


async def snapshots(conn: AsyncConnection, key: UUID, *, study=False) -> tuple[str | None, list[dict]]:
    column = matches.c.study_id if study else matches.c.id
    rows = (await conn.execute(sa.select(matches).where(column == key).order_by(matches.c.study_index))).all()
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


async def page(conn: AsyncConnection, key: UUID, after: int):
    query = sa.select(events).where(events.c.match_id == key, events.c.seq > after).order_by(events.c.seq).limit(128)
    return [envelope(row) for row in await conn.execute(query)]
