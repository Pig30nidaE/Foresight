"""Turns requested games into the immutable configuration that the worker plays."""
import chess
from fastapi import HTTPException
import sqlalchemy as sa

from . import registry
from .play import MATCH_SETTINGS, public_analysis_requested
from .review import REVIEW_SETTINGS


async def prepare(conn, games: list[dict], *, benchmark: str, mode: str | None = None) -> list[dict]:
    """Complete the games in place. The models stay locked until the transaction that stores them ends."""
    names = sorted({game[side] for game in games for side in ("white", "black")})
    query = (sa.select(registry.registry)
             .where(registry.registry.c.id.in_(names))
             .order_by(registry.registry.c.id).with_for_update(read=True))
    catalog = {row["id"]: registry.effective(row) for row in (await conn.execute(query)).mappings()}
    for name in names:
        if name not in catalog:
            raise HTTPException(422, "등록되지 않은 모델입니다.")
        if not catalog[name]["enabled"]:
            raise HTTPException(409, catalog[name]["reason"])
    for game in games:
        snapshots = {side: {key: catalog[game[side]][key] for key in
                            ("id", "provider", "api_model_id", "reasoning_effort")}
                     for side in ("white", "black")}
        variant = game.pop("prompt_variant")
        game.update(start_fen=game.get("start_fen") or chess.STARTING_FEN,
                    settings={**MATCH_SETTINGS, "max_calls": game["max_calls"], "review": REVIEW_SETTINGS,
                              "benchmark": benchmark, "prompt_variant": variant,
                              "public_analysis": public_analysis_requested(variant, snapshots),
                              "time_control": MATCH_SETTINGS["time_control"] if benchmark == "timed" else None},
                    model_settings=snapshots)
        if mode == "position":
            game["settings"]["position_only"] = True
    if await conn.scalar(sa.text("SHOW server_encoding")) != "UTF8":
        raise HTTPException(503, "공개 요약을 저장하려면 UTF8 PostgreSQL 데이터베이스가 필요합니다.")
    return games
