"""Provider records through the public routes, with no calls to external accounts."""
import asyncio
import hashlib
import json
from datetime import datetime, timezone
from email.utils import formatdate
from types import SimpleNamespace

import httpx
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient, MockTransport, Response

from app.api.routes import analysis, games, player, stats
from app.core.config import settings
from app.features.profile.services.review_proof import verify_review_game
from app.models.schemas import Platform
from app.shared.services.lichess import LichessRateLimitedError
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
    app.include_router(analysis.router, prefix="/analysis")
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


@pytest.mark.anyio
async def test_chesscom_millisecond_lower_bound_excludes_earlier_second(records):
    def provider(request):
        if request.url.path.endswith("/archives"):
            return Response(200, json={"archives": ["https://provider.test/player/abe/games/2025/01"]})
        base = {
            "white": {"username": "Abe", "result": "win"},
            "black": {"username": "Bea", "result": "resigned"},
            "time_class": "blitz",
        }
        return Response(200, json={"games": [
            {**base, "uuid": "before", "end_time": 1736800000},
            {**base, "uuid": "after", "end_time": 1736800001},
        ]})

    async with records(provider) as client:
        response = await client.get("/games/chess.com/Abe", params={"since_ms": 1736800000001})
        assert response.status_code == 200
        assert [game["game_id"] for game in response.json()] == ["after"]


@pytest.mark.anyio
@pytest.mark.parametrize("boundary", [(2024, 3, 1), (2025, 1, 1)])
async def test_calendar_boundary_uses_distinct_utc_archives_in_newest_first_order(records, boundary):
    start = int(datetime(*boundary, tzinfo=timezone.utc).timestamp())
    month = datetime.fromtimestamp(start, timezone.utc).strftime("%Y/%m")
    previous = datetime.fromtimestamp(start - 1, timezone.utc).strftime("%Y/%m")
    root = "https://provider.test/player/abe/games/"
    fetched = []

    def provider(request):
        if request.url.path.endswith("/archives"):
            return Response(200, json={"archives": [
                root + month, root + previous, root + month, root + "2023/12", root + "2026/01",
            ]})
        key = request.url.path[-7:]
        fetched.append(key)
        return Response(200, json={"games": [
            {"white": {"username": "Abe", "result": "win"}, "black": {"username": "Bea"},
             "time_class": "blitz", "uuid": str(ts), "end_time": ts}
            for ts in ([start, start + 1] if key == month else [start - 2, start - 1])
        ]})

    async with records(provider) as client:
        url = "/games/chess.com/Abe"
        page = await client.get(url, params={"since_ms": (start - 1) * 1000, "until_ms": start * 1000})
        assert [r["game_id"] for r in page.json()] == [str(start), str(start - 1)]
        assert fetched == [month, previous]
        fetched.clear()
        page = await client.get(url, params={"until_ms": start * 1000 - 1, "max_games": 1})
        assert page.json()[0]["game_id"] == str(start - 1) and fetched == [previous]


@pytest.mark.anyio
@pytest.mark.parametrize("platform,lower,upper", [("chess.com", 2, 1), ("lichess", 2, 1), ("chess.com", 1, 999)])
async def test_empty_record_intervals_do_not_consume_a_provider_request(records, platform, lower, upper):
    def provider(request):
        pytest.fail("No timestamp can fall in this interval")

    async with records(provider) as client:
        response = await client.get(f"/games/{platform}/Abe", params={"since_ms": lower, "until_ms": upper})
        assert response.status_code == 200 and response.json() == []


@pytest.mark.anyio
@pytest.mark.parametrize("platform", ["chess.com", "lichess"])
@pytest.mark.parametrize("bad", [True, 10 ** 30])
async def test_bad_provider_timestamp_does_not_poison_history(records, platform, bad):
    times = iter([bad, 0])

    def provider(request):
        if request.url.path.endswith("/archives"):
            return Response(200, json={"archives": ["https://provider.test/player/abe/games/1970/01"]})
        if platform == "lichess":
            return Response(200, json={"id": "one", "players": {"white": {"user": {"id": "abe"}}},
                                       "createdAt": next(times), "moves": "e4 e5"})
        return Response(200, json={"games": [{"uuid": "one", "white": {"username": "Abe"},
                                              "black": {}, "end_time": next(times)}]})

    async with records(provider) as client:
        url = f"/games/{platform}/Abe"
        assert (await client.get(url)).status_code == 502
        game, = (await client.get(url)).json()
        assert game["played_at"] == "1970-01-01T00:00:00+00:00"
        if platform == "lichess":
            assert '[Date "1970.01.01"]' in game["pgn"]


@pytest.mark.anyio
async def test_lichess_zero_timestamp_bounds_are_forwarded(records):
    requests = []

    def provider(request):
        requests.append(request.url.params)
        return Response(200, text="")

    async with records(provider) as client:
        response = await client.get("/games/lichess/bea", params={"since_ms": 0, "until_ms": 0})
        assert response.status_code == 200
        assert response.json() == []
        assert requests[0]["since"] == "0"
        assert requests[0]["until"] == "0"


@pytest.mark.anyio
async def test_lichess_filtered_full_aggregate_is_not_treated_as_exhaustive(records):
    requests = []

    def provider(request):
        requests.append(request.url.params["perfType"])
        base = {
            "variant": "standard", "speed": "blitz", "status": "mate",
            "players": {"white": {"user": {"id": "bea", "name": "Bea"}}, "black": {}},
        }
        if requests[-1] == "blitz":
            rows = [{**base, "id": "older"}]
        else:
            rows = [{**base, "id": "skipped", "status": "aborted"}, {**base, "id": "newer"}]
        return Response(200, text="".join(json.dumps(row) + "\n" for row in rows))

    async with records(provider) as client:
        aggregate = await client.get("/games/lichess/bea?time_class=all&max_games=2")
        assert [game["game_id"] for game in aggregate.json()] == ["newer"]
        filtered = await client.get("/games/lichess/bea?time_class=blitz&max_games=2")
        assert [game["game_id"] for game in filtered.json()] == ["older"]
        assert requests == ["bullet,blitz,rapid,classical", "blitz"]


@pytest.mark.anyio
@pytest.mark.parametrize("speed", ["all", "blitz"])
async def test_filtered_lichess_rows_do_not_hide_older_games_at_a_page_boundary(records, speed):
    base = {"speed": "blitz", "players": {"white": {"user": {"id": "bea"}}, "black": {}}}
    rows = [
        {**base, "id": "unfinished", "status": "aborted", "createdAt": 7000},
        {**base, "id": "variant", "variant": "chess960", "createdAt": 6000},
        {**base, "id": "one", "createdAt": 5000},
        {**base, "id": "two", "createdAt": 5000},
        {**base, "id": "three", "createdAt": 4000},
    ]
    calls = []

    def provider(request):
        params = request.url.params
        calls.append(params.get("until"))
        assert params["since"] == "3000"
        window = [row for row in rows if row["createdAt"] <= int(params.get("until", "7000"))]
        return Response(200, text="".join(json.dumps(row) + "\n" for row in window[:int(params["max"])]))

    async with records(provider) as client:
        url = f"/games/lichess/bea?time_class={speed}&max_games=3&since_ms=3000"
        first = (await client.get(url)).json()
        assert [game["game_id"] for game in first] == ["one", "two", "three"]
        assert (await client.get(url)).json() == first
        assert calls == [None, "5000"]


@pytest.mark.anyio
@pytest.mark.parametrize("platform", ["lichess", "chess.com"])
async def test_repeated_game_ids_do_not_use_slots_or_inflate_statistics(records, platform):
    requests = []
    fallback = "https://provider.test/game/old"
    if platform == "lichess":
        player = {"white": {"user": {"name": "Abe"}}}
        base = {"speed": "blitz", "players": player, "createdAt": 5000}
        win = {**base, "id": "win", "winner": "white"}
        draw = {**base, "id": "draw"}
        loss = {**base, "id": "old", "winner": "black", "createdAt": 4999}
    else:
        base = {"time_class": "blitz", "end_time": 1738368000, "black": {"username": "Bea"}}
        win = {**base, "uuid": "win", "white": {"username": "Abe", "result": "win"}}
        draw = {**base, "uuid": "draw", "white": {"username": "Abe", "result": "agreed"}}
        loss = {**base, "url": fallback, "end_time": 1738367999, "white": {"username": "Abe", "result": "resigned"}}

    def provider(request):
        if request.url.path.endswith("/archives"):
            return Response(200, json={"archives": [f"https://provider.test/player/abe/games/2025/0{i}" for i in (1, 2)]})
        requests.append(request.url.path)
        rows = [win, win, draw] if len(requests) == 1 else [draw, win, draw, loss, loss]
        if platform == "lichess":
            if len(requests) == 2:
                assert request.url.params["until"] == "5000"
            return Response(200, text="".join(json.dumps(row) + "\n" for row in rows))
        return Response(200, json={"games": rows})

    async with records(provider) as client:
        query = f"{platform}/abe?time_class=all&max_games=3"
        games_list = (await client.get(f"/games/{query}")).json()
        assert [g["game_id"] for g in games_list] == ["win", "draw", "old" if platform == "lichess" else fallback]
        totals = (await client.get(f"/analysis/performance/{query}")).json()
        assert (totals["total_games"], totals["wins"], totals["losses"], totals["draws"]) == (3, 1, 1, 1)
        assert len(requests) == 2
        if platform == "chess.com":
            monthly = await games.chessdotcom_svc.get_player_games("abe", 2025, 1)
            assert [g.game_id for g in monthly] == ["draw", "win", fallback]


@pytest.mark.anyio
@pytest.mark.parametrize("platform", ["lichess", "chess.com"])
async def test_player_history_never_counts_missing_unrelated_or_ambiguous_sides(records, platform):
    names = [("Other", "Visitor"), (None, None), ("Abe", "abe"), ("Abe", None), (None, "ABE")]

    def provider(request):
        if request.url.path.endswith("/archives"):
            return Response(200, json={"archives": ["https://provider.test/player/abe/games/1970/01"]})
        rows = []
        for index, (white, black) in enumerate(names):
            if platform == "lichess":
                players = {"white": {"user": {"name": white}}, "black": {"user": {"name": black}}}
                rows.append({"id": str(index), "speed": "blitz", "players": players, "winner": "black",
                             "createdAt": 9000 - index, "moves": "e4 e5"})
            else:
                rows.append({"uuid": str(index), "time_class": "blitz", "end_time": 9 - index,
                             "white": {"username": white, "result": "resigned"}, "pgn": "1. e4 e5 *",
                             "black": {"username": black, "result": "win"}})
        if platform == "chess.com":
            return Response(200, json={"games": rows})
        params = request.url.params
        window = [r for r in rows if r["createdAt"] <= int(params.get("until", "9000"))]
        return Response(200, text="".join(json.dumps(row) + "\n" for row in window[:int(params["max"])]))

    async with records(provider) as client:
        query = f"{platform}/Abe?time_class=blitz&max_games=2"
        results = (await client.get(f"/games/{query}")).json()
        assert [(g["game_id"], g["result"]) for g in results] == [("3", "loss"), ("4", "win")]
        for item, side in zip(results, ("white", "black"), strict=True):
            source = verify_review_game(item["review_proof"], Platform(platform), item["game_id"],
                                        hashlib.sha256(item["pgn"].encode()).hexdigest())
            assert source.perspective == side and source.color_for("Abe") == side
        totals = (await client.get(f"/analysis/performance/{query}")).json()
        assert (totals["total_games"], totals["wins"], totals["draws"], totals["losses"]) == (2, 1, 0, 1)


@pytest.mark.anyio
async def test_linked_game_filters_before_signing_without_truncating_the_cached_window(records, monkeypatch):
    calls = []
    signed = []
    sign = games.sign_review_game

    def track(game, user):
        signed.append(game.game_id)
        return sign(game, user)

    def provider(request):
        calls.append(request.url.path)
        if request.url.path.endswith("/archives"):
            return Response(200, json={"archives": ["https://provider.test/player/abe/games/1970/01"]})
        base = {"end_time": 10, "white": {"username": "Abe"}, "black": {"username": "Bea"},
                "time_class": "blitz", "pgn": "1. e4 e5 *"}
        return Response(200, json={"games": [{**base, "uuid": f"game-{i}"} for i in range(105)]})

    monkeypatch.setattr(games, "sign_review_game", track)
    async with records(provider) as client:
        url = "/games/chess.com/Abe?time_class=blitz&max_games=500&since_ms=9999&until_ms=10001"
        found, = (await client.get(url + "&game_id=game-104")).json()
        assert found["game_id"] == "game-104" and found["review_proof"]
        assert (await client.get(url + "&game_id=absent")).json() == []
        assert signed == ["game-104"]
        all_games = (await client.get(url)).json()
        assert [game["game_id"] for game in all_games] == [f"game-{i}" for i in range(105)]
        assert len(calls) == 2


@pytest.mark.anyio
async def test_failed_filtered_continuation_does_not_cache_a_short_page(records):
    responses = iter([
        Response(200, text='{"status":"aborted","createdAt":5000}\n'),
        Response(502),
        Response(200, text='{"id":"valid","players":{"white":{"user":{"name":"Bea"}}},"createdAt":5000}\n'),
    ])
    async with records(lambda _: next(responses)) as client:
        url = "/games/lichess/bea?max_games=1"
        assert (await client.get(url)).status_code == 502
        assert [game["game_id"] for game in (await client.get(url)).json()] == ["valid"]


@pytest.mark.anyio
async def test_expired_specific_cache_entry_does_not_hide_fresh_aggregate(monkeypatch):
    from app.shared.services import platform_client

    now = [100.0]
    monkeypatch.setattr(platform_client.time, "monotonic", lambda: now[0])
    cache = GameHistoryCache()
    calls = []

    async def load_specific():
        calls.append("specific")
        return [SimpleNamespace(time_class="blitz")], True

    async def load_aggregate():
        calls.append("aggregate")
        return [SimpleNamespace(time_class="blitz"), SimpleNamespace(time_class="rapid")], True

    await cache.get(("bea", "blitz"), 2, load_specific, refresh=False)
    now[0] += 30
    await cache.get(("bea", "all"), 3, load_aggregate, refresh=False)
    now[0] += 16
    result = await cache.get(("bea", "blitz"), 2, load_specific, refresh=False)
    assert [game.time_class for game in result] == ["blitz"]
    assert calls == ["specific", "aggregate"]


@pytest.mark.anyio
async def test_older_specific_load_cannot_overwrite_an_aggregate_refresh():
    cache = GameHistoryCache()
    started = asyncio.Event()
    resume = asyncio.Event()

    async def specific():
        started.set()
        await resume.wait()
        return [SimpleNamespace(game_id="old", time_class="blitz")], True

    async def aggregate():
        return [SimpleNamespace(game_id="new", time_class="blitz")], True

    old = asyncio.create_task(cache.get(("bea", "blitz"), 1, specific, refresh=False))
    await started.wait()
    refresh = asyncio.create_task(cache.get(("bea", "all"), 2, aggregate, refresh=True))
    # Another player need not wait for the stalled archive.
    async with asyncio.timeout(1):
        await cache.get(("abe", "all"), 1, aggregate, refresh=False)
    await asyncio.sleep(0)
    resume.set()
    await asyncio.gather(old, refresh)
    result = await cache.get(("bea", "blitz"), 1, specific, refresh=False)
    assert [game.game_id for game in result] == ["new"]


@pytest.mark.anyio
async def test_a_complete_small_archive_can_answer_a_larger_request(records):
    requests = []

    def provider(request):
        requests.append(request.url.path)
        return Response(200, json={"archives": []})

    async with records(provider) as client:
        for limit in (1, 500):
            response = await client.get(f"/games/chess.com/Abe?max_games={limit}")
            assert response.status_code == 200 and response.json() == []
    assert len(requests) == 1


@pytest.mark.anyio
@pytest.mark.parametrize(("header", "seconds"), [
    (formatdate(1724301110 + 300, usegmt=True), 300), ("2592000", 2592000), ("0", 60),
    pytest.param("9" * 330, 60, id="timestamp-overflow"),
    pytest.param("1" * 4400, 60, id="integer-overflow"),
    ("Sun, 30 Feb 2025 12:00:00 GMT", 60), ("Mon, 09 Nov 2026 16:10:01", 60),
])
async def test_provider_rate_limit_and_expiry_are_shared_across_routes(records, monkeypatch, header, seconds):
    from app.shared.services import platform_client

    calls = []
    now = 1724301110

    def provider(request):
        calls.append(request.url.path)
        if len(calls) == 1:
            return Response(429, headers={"Retry-After": header})
        return Response(200, text="")

    async with records(provider) as client:
        monkeypatch.setattr(platform_client, "time", SimpleNamespace(time=lambda: now, monotonic=lambda: now))
        response = await client.get("/player/lichess/bea")
        assert response.status_code == 429 and response.headers["retry-after"] == str(seconds)
        now += seconds - 1
        blocked = await client.get("/games/lichess/bea")
        assert blocked.status_code == 429 and blocked.headers["retry-after"] == "1"
        now += 1
        assert (await client.get("/games/lichess/bea")).status_code == 200
        assert calls == ["/user/bea", "/games/user/bea"]


@pytest.mark.anyio
@pytest.mark.parametrize("body", ["<!doctype html>", "[]", "{}", '{"error":"private-marker"}'])
@pytest.mark.parametrize("platform", ["lichess", "chess.com"])
async def test_failed_profile_is_not_confirmed_as_the_requested_name(records, platform, body):
    async with records(lambda _: Response(200, text=body)) as client:
        response = await client.get(f"/player/{platform}/bea")
        assert response.status_code == 502
        assert "private-marker" not in response.text


@pytest.mark.anyio
@pytest.mark.parametrize("platform", ["lichess", "chess.com"])
async def test_profile_distinguishes_unplayed_pools_from_bad_counts_and_recovers(records, platform):
    if platform == "lichess":
        failures = [{"bullet": []}, {"bullet": {"games": "12"}}, {"blitz": {"games": -1}},
                    {"blitz": {"rating": False}}, {"bullet": {"games": "private-marker"}}]
        ready = {"blitz": {"games": 0}, "bullet": None, "rapid": {"rating": 1733, "games": 4}}
    else:
        failures = [{"chess_bullet": {"record": []}}, {"chess_bullet": {"record": {"win": "12"}}},
                    {"chess_blitz": {"record": {"draw": -1}}}, {"chess_blitz": {"last": {"rating": False}}},
                    {"chess_rapid": {"last": "private-marker"}}]
        ready = {"chess_bullet": {"record": None}, "chess_blitz": {"last": None, "record": {}},
                 "chess_rapid": {"record": {"win": 2, "draw": 1, "loss": 1}, "last": {"rating": 1733}}}
    pools = iter([*failures, {}, ready])

    def provider(request):
        if request.url.path.endswith("/stats"):
            return Response(200, json=next(pools))
        if platform == "lichess":
            return Response(200, json={"username": "Bea", "perfs": next(pools), "profile": {"flag": "KR"}})
        return Response(200, json={"username": "Bea", "country": "https://provider.test/country/KR"})

    async with records(provider) as client:
        url = f"/player/{platform}/bea"
        for _ in failures:
            error = await client.get(url)
            assert error.status_code == 502 and "private-marker" not in error.text
        assert (await client.get(url)).json()["preferred_time_class"] is None
        profile = (await client.get(url)).json()
        assert profile["country"] == "KR" and profile["preferred_time_class"] == "rapid"
        assert profile["games_bullet"] is None and profile["games_blitz"] == 0
        assert profile["games_rapid"] == 4 and profile["rating_rapid"] == 1733


@pytest.mark.anyio
@pytest.mark.parametrize("platform", ["lichess", "chess.com"])
async def test_damaged_text_never_becomes_a_signed_game_and_valid_unicode_round_trips(records, platform):
    pgn = '1. e4 {한글 \U0001d11e literal \\u0000} e5 *'
    invalid = [b"\\ud800", b"\\udfff", b"\\u0000", b"\xec\x95", b"\xed\xa0\x80"]
    replies = iter([*invalid, None])

    def provider(request):
        if request.url.path.endswith("/archives"):
            return Response(200, json={"archives": ["https://provider.test/player/abe/games/1970/01"]})
        content = next(replies)
        if platform == "lichess":
            game = {"id": "one", "players": {"white": {"user": {"name": "Abe"}}}}
        else:
            game = {"uuid": "one", "white": {"username": "Abe"}, "black": {}, "end_time": 0}
        game["pgn"] = pgn if content is None else "1. e4 {bad-text} *"
        data = game if platform == "lichess" else {"games": [game]}
        payload = json.dumps(data).encode()
        if content is not None:
            payload = payload.replace(b"bad-text", content)
        return Response(200, content=payload + b"\r\n")

    async with records(provider) as client:
        path = f"/games/{platform}/Abe"
        for _ in invalid:
            res = await client.get(path)
            assert res.status_code == 502 and "review_proof" not in res.text
        item, = (await client.get(path)).json()
        assert item["pgn"] == pgn
        assert verify_review_game(item["review_proof"], Platform(platform), "one", hashlib.sha256(pgn.encode()).hexdigest())
        assert (await client.get(path)).json() == [item]


@pytest.mark.anyio
@pytest.mark.parametrize("suffix", ['{"id":', '{"error":"private-marker"}', "null", '{"players":{}}'])
async def test_truncated_export_never_publishes_partial_history(records, suffix):
    first = json.dumps({"id": "one", "players": {"black": {"user": {"id": "bea"}}}, "speed": "blitz"}) + "\n"
    responses = iter([first + suffix, first + first.replace("one", "two")])
    async with records(lambda _: Response(200, text=next(responses))) as client:
        path = "/games/lichess/bea"
        failed = await client.get(path)
        assert failed.status_code == 502 and "private-marker" not in failed.text
        assert [game["game_id"] for game in (await client.get(path)).json()] == ["one", "two"]


@pytest.mark.anyio
@pytest.mark.parametrize("endpoint", ["games", "analysis/performance", "analysis/openings", "analysis/opponent"])
async def test_invalid_archive_fails_across_analysis_routes_and_can_be_retried(records, endpoint):
    url = "https://provider.test/player/abe/games/2025/01"
    payloads = iter([{}, {"archives": [url.replace("provider.test", "unexpected.test")]},
                     {"archives": [url.replace("01", "13")]}, {"archives": [url]}, {"games": [None]},
                     {"archives": [url]}, {"games": []}])

    def provider(request):
        assert request.url.host == "provider.test"
        return Response(200, json=next(payloads))

    async with records(provider) as client:
        for status in (502, 502, 502, 502, 200):
            assert (await client.get(f"/{endpoint}/chess.com/Abe")).status_code == status


@pytest.mark.anyio
async def test_analysis_keeps_all_speeds_and_last_twenty_results_in_order(records):
    def provider(request):
        rows = [
            {
                "id": str(i), "speed": "bullet" if i % 2 else "blitz",
                "createdAt": 1724301110000 + (i // 2) * 1000, "winner": "white" if i % 2 else "black",
                "players": {"white": {"user": {"id": "bea", "name": "Bea"}}, "black": {}},
            }
            for i in range(24, -1, -1)
        ]
        return Response(200, text="".join(json.dumps(row) + "\n" for row in rows))

    async with records(provider) as client:
        summary = (await client.get("/analysis/performance/lichess/bea?time_class=all")).json()
        opponent = (await client.get("/analysis/opponent/lichess/bea?time_class=all")).json()
    assert (summary["total_games"], summary["wins"], summary["losses"]) == (25, 12, 13)
    assert opponent["frequent_openings"] == summary["top_openings"]
    trend = opponent["result_trend"]
    assert len(trend) == 20
    assert [row["played_at"] for row in trend] == sorted(row["played_at"] for row in trend)
    assert [row["win"] for row in trend[:3]] == [0, 1, 0]


@pytest.mark.anyio
@pytest.mark.parametrize("platform", ["lichess", "chess.com"])
async def test_bad_analysis_number_is_not_cached_and_eval_depth_preserves_mate_sign(records, platform):
    huge = "9" * 400
    pgn = (f'[TimeControl "180+{huge}"]\n\n1. e4 {{[%eval +0.21,15] [%clk {huge}:00:03]}} '
           f'e5 {{[%eval #-3]}} 2. Nf3 {{[%eval -#1,25] [%clk 0:00:03]}} Nc6 {{[%eval {huge}]}} *')
    if platform == "lichess":
        row = {"id": "one", "players": {"white": {"user": {"name": "Abe"}}}, "speed": "blitz"}
    else:
        row = {"uuid": "one", "white": {"username": "Abe"}, "black": {}, "time_class": "blitz", "end_time": 0}
    invalid = ["NaN", "Infinity", "-Infinity", "1e500"]
    scores = iter([*invalid, "0.22"])

    def provider(request):
        if request.url.path.endswith("/archives"):
            return Response(200, json={"archives": ["https://provider.test/player/abe/games/1970/01"]})
        game = {**row, "pgn": pgn, "analysis": [{"eval": "value"}]}
        data = game if platform == "lichess" else {"games": [game]}
        return Response(200, text=json.dumps(data).replace('"value"', next(scores)))

    async with records(provider) as client:
        url = f"/games/{platform}/Abe?time_class=blitz&max_games=100"
        for _ in invalid:
            assert (await client.get(url)).status_code == 502
        game, = (await client.get(url)).json()
        assert game["cp_evals"] == [0.21, -999, -999, None]
        pressure = (await client.get(f"/stats/time-pressure/{platform}/Abe?time_class=blitz&max_games=100")).json()
        assert pressure["overall"]["mine"]["total_moves"] == 1
        assert pressure["overall"]["mine"]["avg_time_spent"] is None


@pytest.mark.anyio
async def test_missing_lichess_clock_does_not_move_an_opponents_clock_or_judgment(records):
    game = {
        "id": "partial", "speed": "blitz", "moves": "e4 e5 Nf3 Nc6 Bb5 a6 Ba4 Nf6",
        "players": {"white": {"user": {"id": "abe"}, "ratingDiff": 0}, "black": {"user": {"name": "Bea"}}},
        "clock": {"initial": 60, "increment": 1},
        "clocks": [6000, 5700, None, 5600, 2751, -1, 0, False],
        "analysis": [None, None, None, {"judgment": {"name": "Mistake"}}, {"judgment": {"name": "Blunder"}}],
    }
    async with records(lambda _: Response(200, json=game)) as client:
        item, = (await client.get("/games/lichess/Abe")).json()
        assert item["rating_change"] == 0 and item["accuracy"] is None and item["rating_white"] is None
        assert "Nf3 Nc6 {[%clk 0:00:56]} 3. Bb5 {[%clk 0:00:27.51]} a6 4. Ba4 {[%clk 0:00:00]} Nf6" in item["pgn"]
        mine = (await client.get("/stats/time-pressure/lichess/Abe")).json()["overall"]["mine"]
        theirs = (await client.get("/stats/time-pressure/lichess/Bea")).json()["overall"]["mine"]
        assert (mine["total_moves"], mine["avg_time_spent"], mine["pressure_moves"]) == (3, 28.51, 2)
        assert mine["under_pressure_quality"]["blunders"] == 1
        assert (theirs["total_moves"], theirs["avg_time_spent"], theirs["pressure_moves"]) == (2, 2, 0)


@pytest.mark.anyio
@pytest.mark.parametrize("platform", ["lichess", "chess.com"])
async def test_malformed_provider_fields_fail_before_caching_and_recover(records, platform):
    if platform == "lichess":
        white = {"user": {"name": "Abe"}, "analysis": {"accuracy": 0}}
        base = {"id": "one", "players": {"white": white}, "moves": "e4 e5"}
        bad = [{"clock": []}, {"moves": ["private-marker"]}, {"opening": {"eco": []}},
               {"players": {"white": {**white, "ratingDiff": "?"}}},
               {"players": {"white": {**white, "analysis": {"accuracy": False}}}}]
    else:
        base = {"uuid": "one", "end_time": 123, "white": {"username": "Abe"},
                "black": {"username": None}, "accuracies": {"white": 0}}
        bad = [{"accuracies": []}, {"accuracies": {"white": 105}}, {"white": {"username": ["private-marker"]}}]
    bad.extend([{"pgn": {"private-marker": 1}}, {"rated": "private-marker"}])
    rows = iter([{**base, **patch} for patch in bad] + [base])

    def provider(request):
        if request.url.path.endswith("/archives"):
            return Response(200, json={"archives": ["https://provider.test/player/abe/games/1970/01"]})
        row = next(rows)
        return Response(200, json=row if platform == "lichess" else {"games": [row]})

    async with records(provider) as client:
        url = f"/games/{platform}/Abe"
        for _ in bad:
            response = await client.get(url)
            assert response.status_code == 502 and "private-marker" not in response.text
        recovered, = (await client.get(url)).json()
        assert recovered["game_id"] == "one" and recovered["accuracy"] == 0


@pytest.mark.anyio
async def test_mixed_fractional_and_whole_seconds_in_provider_clocks(records):
    row = {
        "id": "clocks", "speed": "blitz",
        "players": {"white": {"user": {"name": "Abe"}}, "black": {"user": {"name": "Bea"}}},
        "pgn": "1. e4 {[%clk 0:01:00]} e5 {[%clk 0:00:30]} 2. Nf3 {[%clk 0:00:29.82]} *",
    }
    async with records(lambda _: Response(200, text=json.dumps(row))) as client:
        white = (await client.get("/stats/time-pressure/lichess/abe")).json()["overall"]["mine"]
        black = (await client.get("/stats/time-pressure/lichess/bea")).json()["overall"]["mine"]
    assert white["pressure_moves"] == 1 and black["pressure_moves"] == 0
    assert white["avg_time_spent"] == 30.18
