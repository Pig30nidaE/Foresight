"""Round-robin seasons backed by ordinary arena matches and events."""

import asyncio
from time import monotonic
from typing import Annotated, Literal
from uuid import UUID

import chess
import sqlalchemy as sa
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy.ext.asyncio import AsyncConnection

from . import opening_pool, store
from .play import Benchmark, DEFAULT_VARIANT, MAX_CALLS, play
from .provider_policy import Effort
from .worker import MAX_MATCH_CONCURRENCY, match_concurrency


# Initial selections only. A team may use any enabled registration.
ROSTER = {
    "claude-sonnet-5-5": ("Claude Sonnet 5.5", ("anthropic", "baze")),
    "claude-opus-5-5": ("Claude Opus 5.5", ("anthropic", "baze")),
    "gpt-6.1-terra": ("GPT-6.1 Terra", ("openai", "baze")),
    "gpt-6.2-sol": ("GPT-6.2 Sol", ("openai", "baze")),
    "gemini-3.8-flash": ("Gemini 3.8 Flash", ("vertex", "google", "baze")),
    "gemini-4-hydrogen": ("Gemini 4 Hydrogen", ("vertex", "google", "baze")),
}


def roster(models) -> list[dict]:
    endpoints = {(model["provider"], model["api_model_id"]): model["id"] for model in models}
    return [{"name": name, "api_model_id": model_id,
             "ids": [endpoints[p, model_id] for p in providers if (p, model_id) in endpoints]}
            for model_id, (name, providers) in ROSTER.items()]


ModelId = Annotated[str, Field(min_length=1, max_length=100)]


class Selection(BaseModel):
    model_config = {"extra": "forbid"}

    models: list[ModelId] = Field(min_length=1, max_length=len(ROSTER))
    reasoning_efforts: dict[ModelId, Effort] = Field(default_factory=dict, max_length=len(ROSTER))

    @model_validator(mode="after")
    def selected_models(self):
        ids = set(self.models)
        if len(self.models) != len(ids):
            raise ValueError("Choose each model only once")
        if not self.reasoning_efforts.keys() <= ids:
            raise ValueError("Reasoning levels must belong to selected models")
        return self


class SeasonRequest(Selection):
    name: str = Field(min_length=1, max_length=60)
    models: list[ModelId] = Field(min_length=len(ROSTER), max_length=len(ROSTER))
    legs: Literal[1, 2] = 1
    concurrency: int = Field(default_factory=match_concurrency, ge=1, le=MAX_MATCH_CONCURRENCY)
    engine: bool = True
    max_calls: int = Field(ge=1, le=MAX_CALLS)
    benchmark: Benchmark = "timed"

    @field_validator("name", mode="before")
    @classmethod
    def trim_name(cls, value):
        return value.strip() if isinstance(value, str) else value


async def verify_model(model: dict) -> dict:
    """One real turn, without saving a match, summaries, or provider output."""
    result = {"id": model["id"], "move": None, "error": None}

    async def record(kind, ply, data):
        if kind == "attempt":
            result["error"] = data["error"]

    def accepted(ply, board, move):
        result["move"] = move.uci()

    started = monotonic()
    try:
        # Leave time for the same-origin proxy to return a per-model result.
        async with asyncio.timeout(25):
            outcome = await play(model["id"], model["id"], None, [], 1, record, accepted,
                                 model_settings={"white": model, "black": model},
                                 position_only=True, copy_before=False)
        if result["move"] is None and not result["error"]:
            result["error"] = outcome["reason"]
    except TimeoutError:
        result["error"] = "provider_timeout"
    result["latency_ms"] = round((monotonic() - started) * 1000)
    return result


def build_games(body: SeasonRequest) -> list[dict]:
    players = list(body.models)
    positions = {model: index for index, model in enumerate(players)}
    # Rotate the field around a fixed player. Orient pairs on a circle with
    # one empty seat so every model gets either two or three games as white.
    color_cycle = len(players) + 1
    rounds = len(players) - 1
    concurrency = min(body.concurrency, rounds * (len(players) // 2) * body.legs)
    first_leg = []
    for round_index in range(rounds):
        for index in range(len(players) // 2):
            a, b = players[index], players[-1 - index]
            if (positions[b] - positions[a]) % color_cycle > color_cycle // 2:
                a, b = b, a
            moves, opening = opening_pool.draw_opening()
            first_leg.append({"white": a, "black": b, "start_fen": chess.STARTING_FEN,
                              "moves": moves, "opening_draw": opening, "max_calls": body.max_calls,
                              "prompt_variant": DEFAULT_VARIANT,
                              "season": {"name": body.name, "round": round_index + 1,
                                         "concurrency": concurrency, "legs": body.legs}})
        players = [players[0], players[-1], *players[1:-1]]
    if body.legs == 1:
        return first_leg
    return first_leg + [
        {**game, "white": game["black"], "black": game["white"],
         "season": {**game["season"], "round": game["season"]["round"] + rounds}}
        for game in first_leg
    ]


async def list_seasons(conn: AsyncConnection, limit: int, offset: int) -> dict:
    m = store.matches
    query = (sa.select(
        m.c.study_id.label("id"),
        sa.func.min(m.c.config["season"]["name"].as_string()).label("name"),
        sa.func.min(m.c.created_at).label("created_at"),
        sa.func.count().label("total"),
        sa.func.count().filter(m.c.status.not_in(("queued", "running"))).label("finished"),
        sa.func.count().filter(m.c.status == "running").label("running"),
        sa.func.count().filter(m.c.status == "queued").label("queued"),
    ).where(m.c.mode == "season").group_by(m.c.study_id)
        .order_by(sa.func.min(m.c.created_at).desc(), m.c.study_id.desc())
        .offset(offset).limit(limit + 1))
    rows = (await conn.execute(query)).all()
    return {"seasons": [{"id": str(r.id), "name": r.name, "created_at": r.created_at.isoformat(),
                         "total": r.total, "finished": r.finished, "running": r.running, "queued": r.queued}
                        for r in rows[:limit]], "has_more": len(rows) > limit}


async def get_season(conn: AsyncConnection, key: UUID) -> dict | None:
    m, e = store.matches, store.events
    finished = (sa.select(sa.func.jsonb_build_object(
        "status", e.c.data["status"].as_string(), "result", e.c.data["result"].as_string(),
        "reason", e.c.data["reason"].as_string()))
        .where(e.c.match_id == m.c.id, e.c.seq == m.c.last_seq, e.c.type == "finished")
        .scalar_subquery())
    config = m.c.config
    engine = config["settings"]["review"]["engine"].as_string().is_not(None)
    # Reviews arrive asynchronously. Only a score for this exact move belongs
    # next to its FEN; opening plies have a separate, overlapping numbering.
    r = e.alias("review")
    evaluation = (sa.select(sa.func.jsonb_build_object(
        "stage", sa.case((r.c.type == "review_error", "error"), else_=r.c.data["stage"].as_string()),
        "cp", r.c.data["cp"], "mate", r.c.data["mate"], "wdl", r.c.data["wdl"]))
        .where(r.c.match_id == e.c.match_id, r.c.seq > e.c.seq, r.c.ply == e.c.ply,
               r.c.type.in_(("review", "review_error")))
        .order_by(r.c.seq.desc()).limit(1).scalar_subquery())
    move = (sa.select(sa.func.jsonb_build_object(
        "fen", e.c.data["fen"].as_string(), "uci", e.c.data["uci"].as_string(),
        "evaluation", sa.case((e.c.type == "opening_move", sa.func.jsonb_build_object("stage", "opening")),
                              (engine, evaluation))))
        .where(e.c.match_id == m.c.id, e.c.type.in_(("opening_move", "move")))
        .order_by(e.c.seq.desc()).limit(1).scalar_subquery())
    query = (sa.select(m.c.id, m.c.created_at, m.c.status, config["season"].label("season"),
                       config["white"].as_string().label("white"), config["black"].as_string().label("black"),
                       config["model_settings"]["white"]["reasoning_effort"].as_string().label("white_effort"),
                       config["model_settings"]["black"]["reasoning_effort"].as_string().label("black_effort"),
                       config["max_calls"].as_integer().label("max_calls"), engine.label("engine"),
                       config["settings"]["benchmark"].as_string().label("benchmark"),
                       config["opening_draw"]["line"].label("opening"), finished.label("finished"),
                       sa.case((m.c.status == "running", move), else_=None).label("move"))
             .where(m.c.study_id == key, m.c.mode == "season").order_by(m.c.study_index))
    rows = (await conn.execute(query)).all()
    if not rows:
        return None
    info = rows[0].season
    standings = {}
    games = []
    for row in rows:
        white, black = row.white, row.black
        for model, effort in ((white, row.white_effort), (black, row.black_effort)):
            if model not in standings:
                standings[model] = {"model": model, "reasoning_effort": effort, "played": 0,
                                    "wins": 0, "draws": 0, "losses": 0, "points": 0}
        outcome = row.finished or {}
        result = outcome.get("result")
        if row.status == "completed" and outcome.get("status") == "completed" and result in ("1-0", "0-1", "1/2-1/2"):
            w, b = standings[white], standings[black]
            w["played"] += 1
            b["played"] += 1
            if result == "1/2-1/2":
                for item in (w, b):
                    item["draws"] += 1
                    item["points"] += 1
            else:
                winner, loser = (w, b) if result == "1-0" else (b, w)
                winner["wins"] += 1
                winner["points"] += 3
                loser["losses"] += 1
        last_move = row.move or {}
        games.append({"id": str(row.id), "round": row.season["round"], "white": white, "black": black,
                      "status": row.status, "result": result, "reason": outcome.get("reason"),
                      "opening": row.opening, "fen": last_move.get("fen"), "last_move": last_move.get("uci"),
                      "evaluation": last_move.get("evaluation") if row.engine else None})
    return {"id": str(key), "name": info["name"], "created_at": rows[0].created_at.isoformat(),
            "legs": info["legs"], "concurrency": info["concurrency"], "max_calls": rows[0].max_calls,
            "benchmark": rows[0].benchmark, "engine": rows[0].engine, "matches": games,
            "standings": sorted(standings.values(), key=lambda item: (-item["points"], item["model"]))}


async def cancel_season(conn: AsyncConnection, key: UUID) -> int | None:
    m = store.matches
    condition = sa.and_(m.c.study_id == key, m.c.mode == "season")
    stopped = await store.cancel_active(conn, condition)
    if not stopped and not await conn.scalar(sa.select(sa.exists().where(condition))):
        return None
    return stopped
