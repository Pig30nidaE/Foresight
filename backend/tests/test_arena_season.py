import asyncio
import os
from collections import Counter, defaultdict
from uuid import uuid4

import chess
import pytest
import sqlalchemy as sa
from pydantic import ValidationError
from sqlalchemy.ext.asyncio import create_async_engine

from app.features.arena import opening_pool, season, store


def test_roster_prefers_vertex_for_gemini_and_excludes_unrelated_routes():
    models = [
        {"provider": provider, "api_model_id": "gemini-4-hydrogen", "id": provider + "-hydrogen"}
        for provider in ("baze", "google", "openai", "vertex")
    ]
    models.append({"provider": "google", "api_model_id": "gemini-4-neon", "id": "gemini-4-neon"})
    seats = [seat for seat in season.roster(models) if seat["ids"]]
    assert len(seats) == 1
    assert seats[0]["ids"] == ["vertex-hydrogen", "google-hydrogen", "baze-hydrogen"]


@pytest.mark.parametrize("legs", [1, 2])
def test_round_robin_schedule(monkeypatch, legs):
    count = 6
    draws = []

    def draw():
        draws.append(len(draws))
        return ["e2e4"], {"line": {"eco": "B00", "name": str(draws[-1])}}

    monkeypatch.setattr(opening_pool, "draw_opening", draw)
    models = list(season.ROSTER)
    body = season.SeasonRequest(name="  League  ", models=models, legs=legs, max_calls=8)
    games = season.build_games(body)
    pair_count = count * (count - 1) // 2
    assert len(draws) == pair_count
    assert len(games) == pair_count * legs
    assert all(g["start_fen"] == chess.STARTING_FEN and g["season"]["name"] == "League" for g in games)
    by_round = defaultdict(list)
    pairs = Counter()
    colors = Counter()
    for game in games:
        by_round[game["season"]["round"]].extend((game["white"], game["black"]))
        pairs[frozenset((game["white"], game["black"]))] += 1
        colors[game["white"]] += 1
    assert len(by_round) == 5 * legs
    assert all(len(players) == count and set(players) == set(models) for players in by_round.values())
    assert len(pairs) == pair_count and set(pairs.values()) == {legs}
    assert max(colors.values()) - min(colors.values()) <= 1
    if legs == 2:
        for first, second in zip(games[:pair_count], games[pair_count:]):
            assert (first["white"], first["black"]) == (second["black"], second["white"])
            assert first["moves"] == second["moves"] and first["opening_draw"] == second["opening_draw"]
            assert second["season"]["round"] > first["season"]["round"]


@pytest.mark.parametrize("changes", [
    {"name": "  "}, {"name": "x" * 61}, {"models": list("abcdee")},
    {"models": list("abcde")}, {"models": list("abcdefg")},
    {"models": [*list("abcde"), ""]}, {"concurrency": 0}, {"concurrency": 31},
    {"reasoning_efforts": {"unselected": "low"}}, {"reasoning_efforts": {"gpt-6.1-terra": "max"}},
    {"legs": 3}, {"max_calls": 0}, {"max_calls": 201}, {"extra": True},
])
def test_request_validation(changes):
    data = {"name": "League", "models": list(season.ROSTER), "max_calls": 1} | changes
    with pytest.raises(ValidationError):
        season.SeasonRequest(**data)


@pytest.mark.skipif(not os.getenv("ARENA_TEST_DATABASE_URL"), reason="requires a disposable PostgreSQL database")
def test_season_projection_and_cancellation(monkeypatch):
    monkeypatch.setattr(opening_pool, "draw_opening", lambda: (["e2e4"], {"line": {"eco": "B00", "name": "King pawn"}}))

    async def scenario():
        schema = "arena_test_" + uuid4().hex
        url = os.environ["ARENA_TEST_DATABASE_URL"]
        admin = create_async_engine(url)
        db = create_async_engine(url, connect_args={"server_settings": {"search_path": schema}})
        try:
            async with admin.begin() as conn:
                await conn.execute(sa.schema.CreateSchema(schema))
            async with db.begin() as conn:
                for table in (store.matches, store.events):
                    await conn.run_sync(table.create)
                games = season.build_games(season.SeasonRequest(name="Cup", models=list(season.ROSTER), max_calls=4))
                for game in games:
                    game["settings"] = {"benchmark": "timed", "review": {"engine": "Stockfish 18"}}
                key = await store.enqueue(conn, games, mode="season")
                ids = (await conn.execute(sa.select(store.matches.c.id).where(store.matches.c.study_id == key)
                                          .order_by(store.matches.c.study_index))).scalars().all()
                await conn.execute(store.matches.update().where(store.matches.c.id.in_(ids[:4])).values(status="running"))
                await store.append(conn, ids[0], "finished", 0, {"status": "completed", "result": "1-0", "reason": "checkmate"})
                await store.append(conn, ids[1], "finished", 0, {"status": "completed", "result": "1/2-1/2", "reason": "stalemate"})
                await store.append(conn, ids[2], "finished", 0, {"status": "limit", "result": "*", "reason": "call_limit"})
                await store.append(conn, ids[3], "opening_move", 1, {"uci": "e2e4", "fen": "position", "secret": "hidden"})
                detail = await season.get_season(conn, key)
                assert detail["matches"][3]["fen"] == "position"
                assert detail["matches"][3]["last_move"] == "e2e4"
                assert detail["matches"][3]["opening"] == {"eco": "B00", "name": "King pawn"}
                assert detail["matches"][3]["evaluation"] == {"stage": "opening"}
                await store.append(conn, ids[3], "move", 1, {"uci": "e7e5", "fen": "first"})
                await store.append(conn, ids[3], "review", 1, {"stage": "preview", "cp": -12})
                assert (await season.get_season(conn, key))["matches"][3]["evaluation"]["cp"] == -12
                await store.append(conn, ids[3], "move", 2, {"uci": "g1f3", "fen": "second"})
                await store.append(conn, ids[3], "review", 1, {"stage": "final", "cp": -9})
                assert (await season.get_season(conn, key))["matches"][3]["evaluation"] is None
                await store.append(conn, ids[3], "review", 2, {"stage": "preview", "cp": 31})
                score = {"stage": "final", "cp": None, "mate": 2, "wdl": [1000, 0, 0]}
                await store.append(conn, ids[3], "review", 2, {**score, "pv": ["hidden"]})
                assert (await season.get_season(conn, key))["matches"][3]["evaluation"] == score
                await store.append(conn, ids[3], "move", 3, {"uci": "d7d6", "fen": "third"})
                await store.append(conn, ids[3], "review_error", 3, {"reason": "review_failed"})
                assert (await season.get_season(conn, key))["matches"][3]["evaluation"]["stage"] == "error"
                assert "secret" not in str(detail)
                assert sum(item["played"] for item in detail["standings"]) == 4
                points = {item["model"]: item["points"] for item in detail["standings"]}
                assert set(points) == set(season.ROSTER)
                assert points[games[0]["white"]] == 3
                assert points[games[0]["black"]] == 0
                assert points[games[1]["white"]] == points[games[1]["black"]] == 1
                assert points[games[2]["white"]] == points[games[2]["black"]] == 0
                summary = await season.list_seasons(conn, 1, 0)
                assert (summary["seasons"][0]["finished"], summary["seasons"][0]["running"], summary["seasons"][0]["queued"]) == (3, 1, 11)
                assert not summary["has_more"]
                assert await season.cancel_season(conn, uuid4()) is None
                assert await season.cancel_season(conn, key) == 12
                assert await season.cancel_season(conn, key) == 0
                detail = await season.get_season(conn, key)
                assert detail["matches"][0]["result"] == "1-0"
                assert detail["matches"][3]["fen"] is None
                assert detail["matches"][3]["reason"] == "operator_cancelled"
        finally:
            await db.dispose()
            async with admin.begin() as conn:
                await conn.execute(sa.schema.DropSchema(schema, cascade=True, if_exists=True))
            await admin.dispose()

    asyncio.run(scenario())
