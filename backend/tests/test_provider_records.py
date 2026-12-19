"""Provider records through the public routes, with no calls to external accounts."""
import hashlib
import json

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient, MockTransport, Response

from app.api.routes import games, player, stats
from app.core.config import settings
from app.features.profile.services.review_proof import verify_review_game
from app.models.schemas import Platform
from app.shared.services.lichess import LichessRateLimitedError
from app.shared.services.pgn_parser import parse_pgn
from app.shared.services.platform_client import GameHistoryCache, ProviderRequests


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def records(monkeypatch):
    app = FastAPI()
    app.include_router(player.router, prefix="/player")
    app.include_router(games.router, prefix="/games")
    app.include_router(stats.router, prefix="/stats")
    monkeypatch.setattr(settings, "LICHESS_API_TOKEN", "")
    monkeypatch.setattr(settings, "BRIDGE_JWT_SECRET", "test-only-review-key")
    for service in (games.lichess_svc, games.chessdotcom_svc):
        monkeypatch.setattr(service, "_history", GameHistoryCache())
        monkeypatch.setattr(service, "BASE_URL", "https://provider.test")
    monkeypatch.setattr(games.lichess_svc, "_requests", ProviderRequests("Lichess", LichessRateLimitedError))
    monkeypatch.setattr(games.chessdotcom_svc, "_requests", ProviderRequests("Chess.com"))

    def client(handler):
        monkeypatch.setattr(httpx, "AsyncClient", lambda **options: AsyncClient(transport=MockTransport(handler), **options))
        return AsyncClient(transport=ASGITransport(app=app), base_url="http://records.test")

    return client


@pytest.mark.anyio
async def test_lichess_aggregate_preserves_pgn_perspective_and_reuses_history(records):
    downloads = []
    pgn = '[White "Abe"]\n[Black "Bea"]\n[Result "0-1"]\n\n1. f3 e5 2. g4 Qh4# 0-1'
    game = {
        "id": "KjX2234r", "rated": True, "variant": "standard", "speed": "rapid", "winner": "black",
        "createdAt": 1724301110000, "clock": {"initial": 600, "increment": 5}, "pgn": pgn,
        "players": {
            "white": {"user": {"id": "abe", "name": "Abe"}, "rating": 1510, "ratingDiff": -6},
            "black": {"user": {"id": "bea", "name": "Bea"}, "rating": 1500, "ratingDiff": 6, "analysis": {"accuracy": 96}},
        },
    }

    def provider(request):
        if request.url.path == "/user/bea":
            return Response(200, json={"username": "Bea", "profile": {"flag": "KR"}, "perfs": {"rapid": {"rating": 1506, "games": 5}}})
        assert request.url.path == "/games/user/bea"
        downloads.append(request.url.params)
        fallback = {**game, "id": "ABC12345", "speed": "blitz", "moves": "f3 e5 g4 Qh4#", "clocks": [60000, 59900, 59500, 2927]}
        del fallback["pgn"]
        return Response(200, text=f"{json.dumps(game)}\n\n{json.dumps(fallback)}\n")

    async with records(provider) as client:
        info = (await client.get("/player/lichess/bEA")).json()
        assert (info["country"], info["preferred_time_class"], info["rating_rapid"]) == ("KR", "rapid", 1506)
        first, second = (await client.get("/games/lichess/Bea?time_class=all&max_games=100")).json()
        assert (first["time_class"], first["result"], first["rating_change"], first["accuracy"]) == ("rapid", "win", 6, 96)
        assert first["pgn"] == pgn
        source = verify_review_game(first["review_proof"], Platform.lichess, first["game_id"], hashlib.sha256(pgn.encode()).hexdigest())
        assert source and source.perspective == "black"
        assert second["time_class"] == "blitz"
        assert '[BlackRatingDiff "+6"]' in second["pgn"] and '[WhiteElo "1510"]' in second["pgn"]
        pressure = (await client.get("/stats/time-pressure/lichess/bea?time_class=blitz&max_games=100")).json()
        assert pressure["overall"]["mine"]["pressure_moves"] == 1
        assert len(downloads) == 1
        assert downloads[0]["clocks"] == "true" and downloads[0]["pgnInJson"] == "true"
        assert set(downloads[0]["perfType"].split(",")) == {"bullet", "blitz", "rapid", "classical"}


@pytest.mark.anyio
async def test_cooldown_applies_across_player_games_and_statistics(records):
    requests = []

    def limited(request):
        requests.append(request.url.path)
        return Response(429, headers={"Retry-After": "90"})

    async with records(limited) as client:
        for path in ("player", "games", "stats/first-moves"):
            response = await client.get(f"/{path}/lichess/bea")
            assert response.status_code == 429
            assert int(response.headers["retry-after"]) >= 60
        assert requests == ["/user/bea"]


@pytest.mark.anyio
async def test_chesscom_refresh_does_not_cache_an_archive_failure(records):
    attempts = 0

    def provider(request):
        nonlocal attempts
        if request.url.path.endswith("/archives"):
            return Response(200, json={"archives": ["https://provider.test/player/abe/games/2025/01"]})
        attempts += 1
        if attempts == 1:
            return Response(502)
        game = {
            "uuid": "earlier", "white": {"username": "Abe", "rating": 1572, "result": "resigned"},
            "black": {"username": "Bea", "rating": 1500, "result": "win"}, "end_time": 1736800000,
            "time_class": "blitz", "rated": True, "accuracies": {"white": 75.2, "black": 90.4},
        }
        archive = [game, {**game, "uuid": "daily", "time_class": "daily", "end_time": 1736900000}]
        if attempts > 2:
            archive.append({**game, "uuid": "latest", "time_class": "bullet", "end_time": 1737000000})
        return Response(200, json={"games": archive})

    async with records(provider) as client:
        url = "/games/chess.com/Abe?time_class=all"
        assert (await client.get(url)).status_code == 502
        game, = (await client.get(url)).json()
        assert (game["game_id"], game["result"], game["accuracy"]) == ("earlier", "loss", 75.2)
        recent = (await client.get(f"{url}&refresh=true")).json()
        assert [g["game_id"] for g in recent] == ["latest", "earlier"]
        assert (await client.get(f"{url}&max_games=1")).json() == recent[:1]
        assert attempts == 3


def test_mixed_fractional_and_whole_seconds_in_provider_clocks():
    parsed = parse_pgn('1. e4 {[%clk 0:01:00]} e5 {[%clk 0:00:30]} 2. Nf3 {[%clk 0:00:29.82]} *', pressure_threshold=30)
    assert parsed and parsed.white_time_pressure_moves == 1 and parsed.black_time_pressure_moves == 0
    assert parsed.avg_time_spent_white == 30.18
