"""Win, draw and loss records of each model over every scored match."""
from typing import Literal

import sqlalchemy as sa

from .store import current_names, events, matches

Clock = Literal["all", "timed", "untimed"]
_STATS = ("moves", "timed_moves", "move_ms", "reviewed", "accuracy", "mistakes",
          "requests", "illegal", "format", "input_tokens", "output_tokens")
_OTHER = {"white": "black", "black": "white"}


def _blank() -> dict:
    return {"games": 0, "wins": 0, "draws": 0, "losses": 0, "void": 0, "time_losses": 0, "rule_losses": 0,
            **dict.fromkeys(_STATS, 0)}


def _outcome(game: dict, side: str) -> str:
    if game["status"] != "completed":
        return "void"
    if game["result"] == "1/2-1/2":
        return "draw"
    return "win" if game["result"] == ("1-0" if side == "white" else "0-1") else "loss"


def _add(total: dict, game: dict, side: str) -> None:
    outcome = _outcome(game, side)
    if outcome == "void":
        total["void"] += 1
        return
    total["games"] += 1
    total[{"win": "wins", "draw": "draws", "loss": "losses"}[outcome]] += 1
    if outcome == "loss":
        total["time_losses"] += game["reason"] == "time_forfeit"
        total["rule_losses"] += game["reason"] == "invalid_move"
    for key in _STATS:
        total[key] += game["stats"].get(side, {}).get(key) or 0


def _public(total: dict) -> dict:
    """Replace the running sums with the averages a reader wants."""
    row = {key: value for key, value in total.items() if key not in ("accuracy", "reviewed", "move_ms", "timed_moves")}
    row["accuracy"] = round(total["accuracy"] / total["reviewed"], 1) if total["reviewed"] else None
    row["average_move_ms"] = round(total["move_ms"] / total["timed_moves"]) if total["timed_moves"] else None
    return row


def _order(row: dict):
    score = (row["wins"] + row["draws"] / 2) / row["games"] if row["games"] else -1
    return -score, -row["games"], row["model"]


def overview(games: list[dict]) -> list[dict]:
    """One row per model, best score rate first. Void matches count only as void."""
    table = {}
    for game in games:
        for side in _OTHER:
            _add(table.setdefault(game[side], _blank()), game, side)
    return sorted(({"model": model, **_public(total)} for model, total in table.items()), key=_order)


def detail(games: list[dict], model: str) -> dict:
    """One model's totals, by colour and by opponent, and its scored matches, newest first."""
    # Links to an ID the model had at an earlier provider keep working.
    model = next((game[side] for game in games for side in _OTHER if game.get("ids", {}).get(side) == model), model)
    total, colours, opponents, played = _blank(), {"white": _blank(), "black": _blank()}, {}, []
    for game in games:
        side = next((side for side in _OTHER if game[side] == model), None)
        if side is None:
            continue
        opponent = game[_OTHER[side]]
        for row in (total, colours[side], opponents.setdefault(opponent, _blank())):
            _add(row, game, side)
        outcome = _outcome(game, side)
        if outcome != "void":
            own = _blank()
            _add(own, game, side)
            own = _public(own)
            played.append({"id": game["id"], "opponent": opponent, "color": side, "outcome": outcome,
                           "reason": game["reason"], "ended_at": game["ended_at"], "timed": game["timed"],
                           "plies": game["plies"], "opening": game["opening"],
                           "accuracy": own["accuracy"], "mistakes": own["mistakes"]})
    return {"model": model, "total": _public(total), "white": _public(colours["white"]),
            "black": _public(colours["black"]),
            "opponents": sorted(({"model": name, **_public(row)} for name, row in opponents.items()),
                                key=lambda row: (-row["games"], row["model"])),
            "matches": sorted(played, key=lambda row: row["ended_at"] or "", reverse=True)}


async def load(conn, clock: Clock = "all") -> list[dict]:
    """Ended matches between two different models with each side's totals.

    One-move experiments and interrupted games that were replayed are left out.
    """
    replaced = sa.select(matches.c.config["replaces"].astext).where(matches.c.config["replaces"].astext.is_not(None))
    chosen = sa.select(matches).where(
        matches.c.status.in_(("completed", "limit", "interrupted")),
        sa.func.coalesce(matches.c.mode, "") != "position",
        matches.c.config["white"].astext != matches.c.config["black"].astext,
        sa.cast(matches.c.id, sa.Text).not_in(replaced))
    timed = sa.func.coalesce(sa.func.jsonb_typeof(matches.c.config["settings"]["time_control"]), "null") != "null"
    if clock != "all":
        chosen = chosen.where(timed if clock == "timed" else sa.not_(timed))
    ended = events.alias("ended")
    rows = (await conn.execute(
        sa.select(matches.c.id, matches.c.status, matches.c.config, ended.c.at, ended.c.data)
        .outerjoin(ended, sa.and_(ended.c.match_id == matches.c.id, ended.c.seq == matches.c.last_seq,
                                  ended.c.type == "finished"))
        .where(matches.c.id.in_(chosen.with_only_columns(matches.c.id))))).all()
    # Games still being played count here, so a model's new ID finds its earlier results at once.
    names = current_names((await conn.execute(sa.select(matches.c.config).order_by(matches.c.created_at))).scalars().all())
    # Only scored matches need their move and request totals.
    scored = [row.id for row in rows if row.status == "completed"]
    stats = {row.id: {"white": {}, "black": {}} for row in rows}

    move, data = events.alias("move"), events.c.data
    number = lambda value: sa.cast(value.astext, sa.Numeric)  # noqa: E731
    own_moves = (sa.select(events.c.match_id, data["color"].astext.label("color"), sa.func.count().label("moves"),
                           sa.func.count(number(data["provider_ms"])).filter(data["forced"].astext == "false").label("timed_moves"),
                           sa.func.sum(number(data["provider_ms"])).filter(data["forced"].astext == "false").label("move_ms"))
                 .where(events.c.match_id.in_(scored), events.c.type == "move"))
    requests = (sa.select(events.c.match_id, data["color"].astext.label("color"), sa.func.count().label("requests"),
                          sa.func.count().filter(data["error"].astext == "illegal").label("illegal"),
                          sa.func.count().filter(data["error"].astext == "format").label("format"),
                          sa.func.sum(number(data["usage"]["input_tokens"])).label("input_tokens"),
                          sa.func.sum(number(data["usage"]["output_tokens"])).label("output_tokens"))
                .where(events.c.match_id.in_(scored), events.c.type == "attempt"))
    reviews = (sa.select(events.c.match_id, move.c.data["color"].astext.label("color"),
                         sa.func.count(number(data["accuracy"])).label("reviewed"),
                         sa.func.sum(number(data["accuracy"])).label("accuracy"),
                         sa.func.count().filter(data["grade"].astext == "T6").label("mistakes"))
               .join(move, sa.and_(move.c.match_id == events.c.match_id, move.c.ply == events.c.ply, move.c.type == "move"))
               .where(events.c.match_id.in_(scored), events.c.type == "review", data["stage"].astext == "final"))
    if scored:
        for query in (own_moves, requests, reviews):
            for row in (await conn.execute(query.group_by(events.c.match_id, sa.text("color")))).mappings():
                if row["color"] in _OTHER:
                    stats[row["match_id"]][row["color"]].update(
                        {key: float(value) if key == "accuracy" else int(value)
                         for key, value in row.items() if key in _STATS and value is not None})
    games = []
    for row in rows:
        config, end = row.config, row.data or {}
        games.append({"id": str(row.id), "white": names[config["white"]], "black": names[config["black"]],
                      "ids": {side: config[side] for side in _OTHER}, "status": row.status,
                      "result": end.get("result"), "reason": end.get("reason"),
                      "ended_at": row.at.isoformat() if row.at else None,
                      "timed": bool((config.get("settings") or {}).get("time_control")),
                      "opening": (config.get("opening_draw") or {}).get("name"),
                      "plies": len(config["moves"]) + sum(side.get("moves", 0) for side in stats[row.id].values()),
                      "stats": stats[row.id]})
    return games
