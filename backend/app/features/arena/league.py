"""Round-robin leagues stored as ordinary arena matches grouped by study_id."""
from collections import Counter
from datetime import date, datetime, time, timedelta, timezone
import random
from typing import Annotated, Literal
from uuid import UUID

import chess
from pydantic import BaseModel, Field, field_validator, model_validator
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

from app.db.base import Base
from app.shared.services import opening_db

from .opening_pool import popular_top30
from .play import Benchmark, MATCH_SETTINGS
from .store import current_names, events, matches

MODE = "league"
RECENT = timedelta(hours=1)
RECENT_LIMIT = 12
WIN_POINTS, DRAW_POINTS = 3, 1
KST = timezone(timedelta(hours=9))
MAX_DAYS = 92
_OPENING = ("name", "eco", "games", "rank", "since", "until", "moves")
_BOOK_PLIES = 30  # no named opening is longer


# Registered by the operator and played by league_runner. Its games are ordinary
# matches whose study_id is the league's ID. Older leagues have only the matches.
leagues = sa.Table(
    "arena_leagues", Base.metadata,
    sa.Column("id", sa.Uuid, primary_key=True),
    sa.Column("name", sa.String(100), nullable=False),
    sa.Column("models", JSONB, nullable=False),
    sa.Column("games_per_pair", sa.SmallInteger, nullable=False),
    sa.Column("benchmark", sa.String(16), nullable=False),
    sa.Column("starts_on", sa.Date, nullable=False),
    sa.Column("ends_on", sa.Date, nullable=False),
    sa.Column("starts_at", sa.Time, nullable=False, server_default="00:00"),
    sa.Column("openings", JSONB, nullable=False, server_default="[]"),
    sa.Column("status", sa.String(16), nullable=False),
    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    sa.Column("started_at", sa.DateTime(timezone=True)),
    sa.CheckConstraint("status IN ('draft', 'running', 'paused')", name="ck_arena_league_status"),
)


class LeagueInput(BaseModel):
    model_config = {"extra": "forbid", "str_strip_whitespace": True}

    name: str = Field(min_length=1, max_length=100)
    models: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(min_length=2, max_length=20)
    games_per_pair: Literal[1, 2] = 1
    benchmark: Benchmark = "timed"
    starts_on: date
    ends_on: date
    starts_at: time  # in Korea
    openings: list[Annotated[str, Field(min_length=1, max_length=200)]] = Field(default=[], max_length=30)

    @field_validator("models", "openings")
    @classmethod
    def distinct(cls, value):
        if len(set(value)) != len(value):
            raise ValueError("Choose each model and opening only once")
        return value

    @field_validator("starts_at")
    @classmethod
    def plain_time(cls, value):
        if value.tzinfo:
            raise ValueError("The start time is always in Korean time")
        return value

    @model_validator(mode="after")
    def period(self):
        if not 0 <= (self.ends_on - self.starts_on).days < MAX_DAYS:
            raise ValueError(f"The league must end on or after its first day and last at most {MAX_DAYS} days")
        return self


def pairings(models: list[str]) -> list[tuple[str, str]]:
    """Berger rounds: each model alternates colours from one round to the next.

    With an even field perfect alternation is impossible; this keeps the known
    minimum of len(models) - 2 repeated colours across the whole league.
    """
    size = len(models) - 1 + len(models) % 2  # the rotating seats; always odd
    result = []
    for turn in range(size):
        if size < len(models):
            fixed, other = models[-1], models[turn]
            result.append((fixed, other) if turn % 2 else (other, fixed))
        for i in range(1, size // 2 + 1):
            ahead, behind = models[(turn + i) % size], models[(turn - i) % size]
            result.append((ahead, behind) if i % 2 else (behind, ahead))
    return result


def remaining(models: list[str], games_per_pair: int, played) -> list[tuple[str, str]]:
    """The pairings (white, black) that have no game yet."""
    done = {(row.config["white"], row.config["black"]) for row in played}
    pairs = pairings(models)
    if games_per_pair == 2:
        return [pair for pair in pairs + [pair[::-1] for pair in pairs] if pair not in done]
    return [pair for pair in pairs if pair not in done and pair[::-1] not in done]


def day_of(league, moment: datetime) -> date:
    """A league day lasts from its start time until the same time on the next date."""
    at = league.starts_at
    return (moment.astimezone(KST) - timedelta(hours=at.hour, minutes=at.minute)).date()


def today(league) -> date:
    return day_of(league, datetime.now(KST))


def schedule(league, rows, left: int, day: date) -> list[dict]:
    """Games per day: those started on past days, then the ones left, spread evenly up to the last day.

    It is worked out afresh every day, so teams that join late or games that fell
    behind are spread over the days that remain. After the last day all are due at once.
    """
    started = {}
    for row in rows:
        if not row.config.get("replaces"):  # a replay is not another pairing
            on = day_of(league, row.created_at)
            started[on] = started.get(on, 0) + 1
    days = [{"date": on.isoformat(), "games": count, "started": count} for on, count in sorted(started.items()) if on < day]
    done = started.get(day, 0)
    if not left and not done:
        return days
    first = max(day, league.starts_on)
    last = max(first, league.ends_on)
    open_games = left + done
    for offset in range((last - first).days + 1):
        on = first + timedelta(days=offset)
        games = -(-open_games // ((last - on).days + 1))
        if on == day:
            games = max(games, done)
        if not games:
            break
        open_games -= games
        days.append({"date": on.isoformat(), "games": games, "started": done if on == day else 0})
    return days


def opening_choices() -> list[dict]:
    """The popular openings a league can be limited to."""
    return [{"name": item["name"], "eco": item["eco"], "rank": item["rank"],
             "line": chess.Board().variation_san(map(chess.Move.from_uci, item["moves"]))} for item in popular_top30()]


def resolve_openings(names: list[str], stored: list[dict]) -> list[dict]:
    """Chosen openings with their moves. They are kept with the league, as the popular 30 change every month."""
    known = {item["name"]: item for item in stored}
    if not known.keys() >= set(names):
        known = {item["name"]: {key: item[key] for key in _OPENING} for item in popular_top30()} | known
    return [known[name] for name in names]


def next_opening(used: Counter, chosen: list[dict]) -> dict:
    """Draw one of the chosen openings, or of the popular 30, among those played least in this league."""
    pool = chosen or popular_top30()
    least = min(used[item["name"]] for item in pool)
    item = random.choice([item for item in pool if used[item["name"]] == least])
    return {"moves": list(item["moves"]), "opening_draw": {key: item[key] for key in _OPENING if key != "moves"}}


def standings(games: list[dict]) -> list[dict]:
    table = {}
    for game in games:
        for model in (game["white"], game["black"]):
            table.setdefault(model, {"model": model, "played": 0, "wins": 0, "draws": 0, "losses": 0,
                                     "points": 0, "unscored": 0, "total": 0})["total"] += 1
        white, black = table[game["white"]], table[game["black"]]
        if game["status"] in ("queued", "running"):
            continue
        if game["status"] != "completed":
            white["unscored"] += 1
            black["unscored"] += 1
            continue
        white["played"] += 1
        black["played"] += 1
        if game["result"] == "1/2-1/2":
            for row in (white, black):
                row["draws"] += 1
                row["points"] += DRAW_POINTS
        else:
            winner, loser = (white, black) if game["result"] == "1-0" else (black, white)
            winner["wins"] += 1
            winner["points"] += WIN_POINTS
            loser["losses"] += 1
    return sorted(table.values(), key=lambda row: (-row["points"], -row["wins"], row["model"]))


def current(rows) -> list:
    """Rows without the interrupted games that a later replay stands in for."""
    replaced = {row.config.get("replaces") for row in rows}
    return [row for row in rows if str(row.id) not in replaced]


async def history(conn) -> list[dict]:
    """Every league that has started, newest first. The next one leads as soon as none is under way."""
    started = sa.func.min(matches.c.created_at)
    rows = await conn.execute(sa.select(matches.c.study_id, started.label("started_at"), sa.func.count().label("games"))
                              .where(matches.c.mode == MODE, matches.c.config["replaces"].astext.is_(None))
                              .group_by(matches.c.study_id))
    found = {row.study_id: {"name": None, "started_at": row.started_at, "games": row.games} for row in rows}
    managed = (await conn.execute(sa.select(leagues).order_by(leagues.c.started_at.desc().nulls_last(),
                                                             leagues.c.created_at.desc()))).all()
    drafts = [row for row in managed if row.started_at is None]
    newest = next((row for row in managed if row.started_at), None)
    upcoming = drafts[:1] if newest is None or await _over(conn, newest) else []
    for row in [row for row in managed if row.started_at] + upcoming:
        planned = len(pairings(row.models)) * row.games_per_pair
        found[row.id] = {"name": row.name, "started_at": row.started_at or row.created_at,
                         "games": max(planned, found.get(row.id, {"games": 0})["games"])}
    first = {row.id for row in upcoming}
    order = sorted(found.items(), key=lambda entry: (entry[0] in first, entry[1]["started_at"]), reverse=True)
    return [{"id": str(key), "name": item["name"], "created_at": item["started_at"].isoformat(), "games": item["games"]}
            for key, item in order]


async def _over(conn, league) -> bool:
    rows = current((await conn.execute(sa.select(matches).where(matches.c.study_id == league.id, matches.c.mode == MODE))).all())
    return (not remaining(league.models, league.games_per_pair, rows)
            and not any(row.status in ("queued", "running") for row in rows))


async def boards(conn, rows) -> list[dict]:
    """The current position and outcome of each match row, for small boards."""
    latest = (await conn.execute(
        sa.select(events.c.match_id, events.c.type, events.c.ply, events.c.data, events.c.at)
        .distinct(events.c.match_id, events.c.type)
        .where(events.c.match_id.in_([row.id for row in rows]), events.c.type.in_(("move", "finished")))
        .order_by(events.c.match_id, events.c.type, events.c.seq.desc())
    )).all()
    found = {(row.match_id, row.type): row for row in latest}
    names = {}
    for row in await conn.execute(
            sa.select(events.c.match_id, events.c.data["fen"].astext.label("fen"))
            .where(events.c.match_id.in_([row.id for row in rows]), events.c.type == "move", events.c.ply <= _BOOK_PLIES)
            .order_by(events.c.seq)):
        if label := opening_db.opening_label(row.fen):
            names[row.match_id] = label["name"]
    games = []
    for row in rows:
        config = row.config
        move, end = found.get((row.id, "move")), found.get((row.id, "finished"))
        if move:
            fen, last = move.data["fen"], move.data["uci"]
        else:
            board = chess.Board(config["start_fen"])
            for uci in config["moves"]:
                board.push_uci(uci)
            fen, last = board.fen(), config["moves"][-1] if config["moves"] else None
        games.append({"id": str(row.id), "white": config["white"], "black": config["black"], "status": row.status,
                      "timed": bool(config["settings"].get("time_control")),
                      "result": end.data.get("result") if end else None, "reason": end.data.get("reason") if end else None,
                      "ply": len(config["moves"]) + (move.ply if move else 0), "fen": fen, "last_move": last,
                      "ended_at": end.at.isoformat() if end else None,
                      "opening": names.get(row.id) or (config.get("opening_draw") or {}).get("name")})
    return games


async def live_boards(conn) -> list[dict]:
    """Every running match, then those played out within RECENT, newest first. Leagues or not."""
    end = sa.select(events.c.at).where(events.c.match_id == matches.c.id, events.c.seq == matches.c.last_seq,
                                       events.c.type == "finished").scalar_subquery()
    running = (await conn.execute(sa.select(matches).where(matches.c.status == "running")
                                  .order_by(matches.c.created_at, matches.c.study_index, matches.c.id))).all()
    ended = (await conn.execute(sa.select(matches).where(matches.c.status != "interrupted",
                                                               end > sa.func.now() - RECENT)
                                .order_by(end.desc(), matches.c.id).limit(RECENT_LIMIT))).all()
    rows = [*running, *ended]
    if not rows:
        return []
    # The newest event of each kind is all the spectator clock needs.
    latest = (await conn.execute(
        sa.select(events.c.match_id, events.c.seq, events.c.type, events.c.ply, events.c.at, events.c.data["color"].label("color"),
                  events.c.data["state"].label("state"), events.c.data["clock_ms"].label("clock_ms"))
        .distinct(events.c.match_id, events.c.type)
        .where(events.c.match_id.in_([row.id for row in rows]),
               events.c.type.in_(("turn", "attempt", "retry", "resumed", "move", "finished")))
        .order_by(events.c.match_id, events.c.type, events.c.seq.desc())
    )).all()
    clocks = {}
    for event in sorted(latest, key=lambda event: event.seq):
        clocks.setdefault(event.match_id, []).append({
            "seq": event.seq, "type": event.type, "ply": event.ply, "at": event.at.isoformat(),
            "data": {"color": event.color, "state": event.state, "clock_ms": event.clock_ms}})
    return [{**game, "created_at": row.created_at.isoformat(), "clock_events": clocks.get(row.id, [])}
            for row, game in zip(rows, await boards(conn, rows))]


async def snapshot(conn, key: UUID | None = None) -> dict | None:
    """The requested league, or the one under way or coming up, or else the last."""
    if key is None:
        started = await history(conn)
        if not started:
            return None
        key = UUID(started[0]["id"])
    league = (await conn.execute(sa.select(leagues).where(leagues.c.id == key))).one_or_none()
    every = (await conn.execute(sa.select(matches).where(matches.c.study_id == key, matches.c.mode == MODE)
                                .order_by(matches.c.study_index))).all()
    rows = current(every)
    if not rows and league is None:
        return None
    games = await boards(conn, rows) if rows else []
    names = current_names([row.config for row in rows])
    pairs_left = remaining(league.models, league.games_per_pair, rows) if league else []
    # Games still to be drawn up count as waiting, so every registered team is in the table from the start.
    left = [{"white": white, "black": black, "status": "queued"} for white, black in pairs_left]
    table = standings([{**game, "white": names.get(game["white"], game["white"]),
                        "black": names.get(game["black"], game["black"])} for game in [*games, *left]])
    settings = rows[-1 if league else 0].config["settings"] if rows else {
        **MATCH_SETTINGS, "benchmark": league.benchmark,
        "time_control": MATCH_SETTINGS["time_control"] if league.benchmark == "timed" else None}
    return {"id": str(key), "name": league.name if league else None, "status": league.status if league else None,
            "created_at": (league.started_at or league.created_at if league else rows[0].created_at).isoformat(), "settings": settings,
            "starts_on": league.starts_on.isoformat() if league else None,
            "ends_on": league.ends_on.isoformat() if league else None,
            "starts_at": f"{league.starts_at:%H:%M}" if league else None,
            "schedule": schedule(league, every, len(left), today(league)) if league else [],
            "games": len(games) + len(left), "standings": table, "matches": games}
