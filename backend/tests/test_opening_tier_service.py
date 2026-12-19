import asyncio
import csv
import io
import json
from datetime import date, timedelta

import chess
import httpx
import pytest

import app.features.opening_tier.services.opening_tier_service as opening_tier_service
from app.features.opening_tier.services.opening_tier_service import (
    OpeningTierService,
    _OpeningNode,
    _LICHESS_RATINGS_PARAMS,
    _compute_date_range,
)


@pytest.fixture(autouse=True)
def isolated_cache(monkeypatch, tmp_path):
    monkeypatch.setattr(opening_tier_service, "_LATEST_CACHE_PATH", tmp_path / "tiers.json")
    monkeypatch.setattr(opening_tier_service.settings, "SUPABASE_URL", "")
    monkeypatch.setattr(opening_tier_service, "CATALOG_REQUEST_DELAY", 0)
    monkeypatch.setattr(opening_tier_service, "REQUEST_DELAY", 0)


@pytest.mark.asyncio
async def test_cache_only_miss_does_not_contact_explorer_or_remote_storage(monkeypatch):
    monkeypatch.setattr(opening_tier_service.settings, "SUPABASE_URL", "https://storage.invalid")
    monkeypatch.setattr(opening_tier_service.settings, "SUPABASE_SERVICE_ROLE_KEY", "test")

    async def forbid_network(*args, **kwargs):
        pytest.fail("cache-only requests must stay offline")

    monkeypatch.setattr(opening_tier_service.httpx.AsyncClient, "send", forbid_network)
    with pytest.raises(RuntimeError, match="warming"):
        await OpeningTierService().get_opening_tiers(1400, "blitz", "white")


@pytest.mark.asyncio
async def test_waiters_share_a_failed_scan_but_later_requests_can_retry(monkeypatch):
    svc = OpeningTierService()
    calls = []
    started, finish = asyncio.Event(), asyncio.Event()

    async def collect(rating, speed, **kwargs):
        calls.append((rating, speed))
        started.set()
        await finish.wait()
        if len(calls) == 1:
            raise RuntimeError("Explorer unavailable")
        return {
            "A46": _OpeningNode("A46", "Indian Game", "white", 60, 20, 20, 3),
            "B20": _OpeningNode("B20", "Sicilian Defense", "black", 60, 20, 20, 2),
        }

    monkeypatch.setattr(svc, "_fetch_openings", collect)
    def read(side, rating=1400):
        return asyncio.create_task(svc.get_opening_tiers(rating, "blitz", side, allow_fetch_if_missing=True))

    first = read("white")
    await started.wait()
    waiting = read("black")
    other = read("white", 1800)
    await asyncio.sleep(0)
    finish.set()
    results = await asyncio.gather(first, waiting, other, return_exceptions=True)
    assert all(isinstance(result, RuntimeError) for result in results[:2])
    assert results[2][0][0]["eco"] == "A46"
    white, black = await asyncio.gather(read("white"), read("black"))
    assert (white[0][0]["eco"], black[0][0]["eco"]) == ("A46", "B20")
    assert calls == [(1400, "blitz"), (1800, "blitz"), (1400, "blitz")]


@pytest.mark.asyncio
async def test_cancelling_a_collector_does_not_poison_the_waiter_or_publish_partial_data(monkeypatch):
    svc = OpeningTierService()
    started = asyncio.Event()

    async def collect(rating, speed, **kwargs):
        if not started.is_set():
            started.set()
            await asyncio.Future()
        return {"A46": _OpeningNode("A46", "Indian Game", "white", 60, 20, 20, 3)}

    monkeypatch.setattr(svc, "_fetch_openings", collect)
    async def read():
        return await svc.get_opening_tiers(1400, "rapid", "white", allow_fetch_if_missing=True)

    first = asyncio.create_task(read())
    await started.wait()
    waiting = asyncio.create_task(read())
    with pytest.raises(RuntimeError, match="warming"):
        await svc.get_opening_tiers(1400, "rapid", "white")
    first.cancel()
    with pytest.raises(asyncio.CancelledError):
        await first
    rows, *_ = await asyncio.wait_for(waiting, timeout=1)
    assert rows[0]["eco"] == "A46"
    assert (await OpeningTierService().get_opening_tiers(1400, "rapid", "white"))[0] == rows


@pytest.mark.asyncio
@pytest.mark.parametrize("damage", [
    {"since": "not-a-date"}, {"until": "2026-02-27"}, {"stamp": "2026-01-15"},
    {"row": None}, {"row": {"eco": "A46"}}, {"total_games": 99}, {"duplicate": True},
    {"white_wins": True}, {"win_rate": float("nan")}, {"tier": "X"}, {"name": " "},
])
async def test_corrupt_snapshot_is_not_served_or_installed_from_remote(monkeypatch, damage):
    row = {"eco": "A46", "name": "Indian Game", "name_ko": "", "tier": "B",
           "white_wins": 60, "black_wins": 20, "draws": 20, "total_games": 100,
           "win_rate": 0.6, "draw_rate": 0.2, "tier_score": 0.4, "is_minor": False, "moves": None}
    payload = {"logic_version": opening_tier_service.CACHE_LOGIC_VERSION,
               "since": "2026-02-01", "until": "2026-02-28", "stamp": "2026-03-01",
               "items": {"1400|blitz|white": [row]}}
    if damage.get("duplicate"):
        payload["items"]["1400|blitz|white"].append(dict(row))
    elif "row" in damage:
        payload["items"]["1400|blitz|white"] = [damage["row"]]
    elif damage.keys() & row.keys():
        row.update(damage)
    else:
        payload.update(damage)
    path = opening_tier_service._LATEST_CACHE_PATH
    path.write_text(json.dumps(payload))
    svc = OpeningTierService()
    with pytest.raises(RuntimeError, match="warming"):
        await svc.get_opening_tiers(1400, "blitz", "white")
    path.unlink()

    async def remote():
        return payload

    async def unavailable(*args, **kwargs):
        raise RuntimeError("Unavailable")

    monkeypatch.setattr(svc, "_load_cache_payload_from_supabase", remote)
    monkeypatch.setattr(svc, "_fetch_openings", unavailable)
    with pytest.raises(RuntimeError, match="Unavailable"):
        await svc.get_opening_tiers(1400, "blitz", "white", allow_fetch_if_missing=True)
    assert not path.exists()


@pytest.mark.asyncio
async def test_empty_collection_does_not_replace_previous_month(monkeypatch):
    svc = OpeningTierService()
    month = ("2026-02-01", "2026-02-28")
    monkeypatch.setattr(opening_tier_service, "_compute_date_range", lambda: month)

    async def collect(*args, **kwargs):
        return {"A46": _OpeningNode("A46", "Indian Game", "white", 60, 20, 20, 3)} if month[0] == "2026-02-01" else {}

    monkeypatch.setattr(svc, "_fetch_openings", collect)
    previous = await svc.get_opening_tiers(1400, "blitz", "white", allow_fetch_if_missing=True)
    month = ("2026-03-01", "2026-03-31")
    with pytest.raises(RuntimeError):
        await svc.get_opening_tiers(1400, "blitz", "white", allow_fetch_if_missing=True)
    for reader in (svc, OpeningTierService()):
        assert await reader.get_opening_tiers(1400, "blitz", "white") == previous


@pytest.mark.asyncio
async def test_assign_tiers_no_cache(monkeypatch):
    svc = OpeningTierService()

    # 탐색 시간 단축을 위해 카탈로그/폴백 임계값을 축소
    monkeypatch.setattr(
        opening_tier_service,
        "OPENINGS_CATALOG",
        [{"eco": "A00", "name": "Fake Opening", "moves": ["e2e4", "e7e5", "g1f3"]}],
    )
    monkeypatch.setattr(opening_tier_service, "MIN_CATALOG_RESULTS", 1)

    async def fake_fetch(client, fen, rating, speed, since, until):
        # always return a single opening entry for the starting position
        return {
            "opening": {"eco": "A00", "name": "Fake Opening"},
            "white": 600,
            "draws": 200,
            "black": 200,
            "moves": [],
        }

    monkeypatch.setattr(svc, "_fetch_position", fake_fetch)

    tiers, period, collected_at = await svc.get_opening_tiers(1400, "blitz", "white", allow_fetch_if_missing=True)
    assert tiers, "service should return at least one entry"
    assert tiers[0]["eco"] == "A00"
    assert tiers[0]["tier"] in ("S", "A", "B", "C", "D")
    assert collected_at

    # 현재 로직은 요청 결과를 메모리 캐시에 적재하므로
    # 동일 인자 재호출 시 추가 fetch 없이 캐시를 반환해야 함
    called = {"count": 0}

    async def counting_fetch(client, fen, rating, speed, since, until):
        called["count"] += 1
        return await fake_fetch(client, fen, rating, speed, since, until)

    monkeypatch.setattr(svc, "_fetch_position", counting_fetch)
    tiers2, _, _ = await svc.get_opening_tiers(1400, "blitz", "white", allow_fetch_if_missing=True)
    assert tiers2 == tiers
    assert called["count"] == 0, "cache hit should prevent additional fetching"
    # A process starting later should serve the same cache without collection.
    restored = await OpeningTierService().get_opening_tiers(1400, "blitz", "white")
    assert restored == (tiers, period, collected_at)


@pytest.mark.parametrize("name", ['=1+1', '  +2', '-3', '@test', '\tvalue', '\nvalue'])
def test_csv_keeps_provider_names_literal_without_changing_cached_or_json_values(name):
    svc = OpeningTierService()
    rows = svc._assign_tiers({"A46": _OpeningNode("A46", name, "white", 40, 10, 50, 3)})["white"]
    csv_bytes = svc.export_to_csv(rows, 1400, "blitz", "white")
    data = io.StringIO(csv_bytes.decode(), newline="")
    next(data)  # export metadata
    result, = csv.DictReader(data)
    assert result["name"] == "'" + name
    assert result["tier"] in {"S", "A", "B", "C", "D"}
    assert json.loads(svc.export_to_json_bytes(rows, 1400, "blitz", "white"))["openings"][0]["name"] == name


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", [
    503, [], {"white": -1}, {"draws": None}, {"black": True}, {"black": 1.5},
    {"opening": "A46"}, {"opening": {"eco": "?", "name": "unknown"}},
    {"moves": None}, {"moves": [{"uci": "g1f3", "white": 30, "draws": 0}]},
])
async def test_incomplete_scan_never_replaces_previous_results(monkeypatch, failure):
    svc = OpeningTierService()
    monkeypatch.setattr(opening_tier_service, "OPENINGS_CATALOG", [
        {"eco": "A46", "name": "Indian Game", "moves": ["d2d4", "g8f6", "g1f3"]},
        {"eco": "B20", "name": "Sicilian Defense", "moves": ["e2e4", "c7c5"]},
    ])
    monkeypatch.setattr(opening_tier_service, "MAX_CONCURRENT", 1)
    monkeypatch.setattr(opening_tier_service, "MIN_CATALOG_RESULTS", 1)
    calls = []
    valid = {"white": 60, "draws": 20, "black": 20, "moves": []}

    async def send(client, request, **kwargs):
        calls.append(request.url.params.get("since"))
        if len(calls) != 4:
            return httpx.Response(200, json=valid, request=request)
        if failure == 503:
            return httpx.Response(503, request=request)
        body = {**valid, **failure} if isinstance(failure, dict) else failure
        return httpx.Response(200, json=body, request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    await svc.get_opening_tiers(1400, "blitz", "white", allow_fetch_if_missing=True)
    saved = opening_tier_service._LATEST_CACHE_PATH.read_bytes()
    with pytest.raises(RuntimeError):
        await svc.get_opening_tiers(1800, "blitz", "white", allow_fetch_if_missing=True)
    assert len(calls) == 4 and all(calls)
    assert opening_tier_service._LATEST_CACHE_PATH.read_bytes() == saved
    with pytest.raises(RuntimeError, match="warming"):
        await svc.get_opening_tiers(1800, "blitz", "white")




def test_bracket_labels():
    svc = OpeningTierService()
    labels = svc.get_bracket_labels("blitz")
    assert [l.lichess_rating for l in labels] == [1000, 1400, 1800, 2200, 2500]
    assert [l.label_chesscom for l in labels] == ["1000,1200", "1400,1600", "1800,2000", "2200", "2500"]
    assert all(l.label_lichess for l in labels)
    assert all(l.label_chesscom for l in labels)


def test_minor_variation_flag_without_level2_aggregation():
    svc = OpeningTierService()
    openings = {
        # Level2로 묶지 않고 ECO 단위로 남겨야 함
        "B90": _OpeningNode(
            eco="B90",
            name="Sicilian Defense: Najdorf, English Attack",
            opening_side="black",
            white_wins=150,
            draws=50,
            black_wins=200,
            depth=8,
            moves=["e2e4", "c7c5", "g1f3", "d7d6"],
        ),
        "B97": _OpeningNode(
            eco="B97",
            name="Sicilian Defense: Najdorf, Poisoned Pawn Variation",
            opening_side="black",
            white_wins=120,
            draws=40,
            black_wins=180,
            depth=10,
            moves=["e2e4", "c7c5", "g1f3", "d7d6", "d2d4"],
        ),
        # 픽률 1% 미만으로 탈락해야 하는 항목
        "A40": _OpeningNode(
            eco="A40",
            name="Queen's Pawn Game",
            opening_side="black",
            white_wins=0,
            draws=0,
            black_wins=1,
            depth=4,
            moves=["d2d4", "e7e6", "c2c4", "d7d5"],
        ),
    }

    result = svc._assign_tiers(openings)["black"]
    assert result, "at least one aggregated result should remain"
    assert len(result) == 2, "minor variation should remain searchable with is_minor flag"
    visible = [r for r in result if not r.get("is_minor", False)]
    hidden = [r for r in result if r.get("is_minor", False)]
    assert len(visible) == 1
    assert len(hidden) == 1
    assert visible[0]["name"] == "Sicilian Defense: Najdorf, Poisoned Pawn Variation"
    # prefix 관계(B90 -> B97) parent 제거가 먼저 적용되어
    # 더 구체적인 라인(B97) 표본만 남습니다.
    assert visible[0]["total_games"] == 340


def test_redesigned_rating_mapping_and_window():
    assert _LICHESS_RATINGS_PARAMS[1000] == [1000, 1200]
    assert _LICHESS_RATINGS_PARAMS[1400] == [1400, 1600]
    assert _LICHESS_RATINGS_PARAMS[1800] == [1800, 2000]
    assert _LICHESS_RATINGS_PARAMS[2200] == [2200]
    assert _LICHESS_RATINGS_PARAMS[2500] == [2500]
    since, until = _compute_date_range()
    assert len(since) == 10 and len(until) == 10


def test_compute_date_range_is_previous_calendar_month_window():
    since, until = _compute_date_range()
    assert len(since) == 10 and len(until) == 10
    since_day = date.fromisoformat(since)
    until_day = date.fromisoformat(until)
    # 전달 1일~말일
    assert since_day.day == 1
    assert since_day <= until_day
    assert since_day.month == until_day.month
    assert since_day.year == until_day.year
    assert (until_day + timedelta(days=1)).day == 1


def test_filter_openings_matches_by_substring_not_exact_name():
    openings = [
        {"eco": "B10", "name": "Caro-Kann Defense", "name_ko": "카로칸 디펜스"},
        {"eco": "B20", "name": "Sicilian Defense", "name_ko": "시실리안 디펜스"},
    ]

    result = OpeningTierService.filter_openings(openings, "kann")
    assert len(result) == 1
    assert result[0]["eco"] == "B10"


def test_filter_openings_ignores_spaces_and_punctuation():
    openings = [
        {"eco": "B10", "name": "Caro-Kann Defense", "name_ko": "카로칸 디펜스"},
    ]

    # 공백/하이픈/콜론 차이가 있어도 동일 문자열 포함으로 검색되어야 한다.
    result_en = OpeningTierService.filter_openings(openings, "caro kann")
    result_ko = OpeningTierService.filter_openings(openings, "카로칸디펜스")

    assert len(result_en) == 1
    assert len(result_ko) == 1


@pytest.mark.asyncio
async def test_catalog_uses_eco_range_for_opening_side(monkeypatch):
    svc = OpeningTierService()
    monkeypatch.setattr(
        opening_tier_service,
        "OPENINGS_CATALOG",
        [{"eco": "A46", "name": "Indian Game", "moves": ["d2d4", "g8f6", "g1f3"]}],
    )

    async def fake_fetch(client, fen, rating, speed, since, until):
        return {
            "opening": {"eco": "A46", "name": "Indian Defense: Knights Variation"},
            "white": 500,
            "draws": 200,
            "black": 500,
            "moves": [],
        }

    monkeypatch.setattr(svc, "_fetch_position", fake_fetch)
    async with httpx.AsyncClient() as client:
        result = await svc._catalog_explore(client, 1400, "blitz", "2026-02-01", "2026-02-28", min_games=100)
    opening, = result.values()
    # 이름에 Defense가 있어도 A46은 white 대역 규칙을 우선 적용
    assert (opening.eco, opening.opening_side) == ("A46", "white")


@pytest.mark.asyncio
async def test_catalog_and_fallback_count_each_named_variation_once(monkeypatch):
    prefix = ["d2d4", "g8f6"]
    monkeypatch.setattr(opening_tier_service, "OPENINGS_CATALOG", [
        {"eco": "A46", "name": "Knights", "moves": [*prefix, "g1f3"]},
        {"eco": "A46", "name": "Bishop", "moves": [*prefix, "c1f4"]},
    ])
    positions = []
    counts = {"white": 40, "draws": 10, "black": 50}

    async def respond(request):
        board = chess.Board(request.url.params["fen"])
        positions.append(board.fen())
        if board.ply() == 3:
            name = "Knights" if board.piece_at(chess.F3) else "Bishop"
            return httpx.Response(200, json={**counts, "opening": {"eco": "A46", "name": name}, "moves": []})
        moves = {0: ["0000", "a7a6", "a1a8", "d2d4"], 1: ["g8f6"], 2: ["g1f3"]}
        return httpx.Response(200, json={**counts, "moves": [{**counts, "uci": m} for m in moves[board.ply()]]})

    svc = OpeningTierService()
    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        nodes = await svc._fetch_openings(1400, "blitz", client=client, since="2025-01-01", until="2025-01-31")
    rows = svc._assign_tiers(nodes)["white"]
    assert sorted(row["name"] for row in rows) == ["Bishop", "Knights"]
    assert sum(row["total_games"] for row in rows) == 200
    assert len(positions) == 5  # root, two legal prefixes, two distinct third moves


@pytest.mark.asyncio
async def test_fetch_position_uses_redesigned_rating_bucket_mapping(monkeypatch):
    svc = OpeningTierService()
    captured: list[str] = []

    async def fake_fetch_single(client, fen, ratings_str, speed, since, until):
        captured.append(ratings_str)
        return {}

    monkeypatch.setattr(svc, "_fetch_single", fake_fetch_single)
    fen = "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1"
    async with httpx.AsyncClient() as client:
        for rating in [1000, 1400, 1800, 2200, 2500]:
            await svc._fetch_position(client, fen, rating, "blitz", "2026-02-01", "2026-02-28")

    assert captured == ["1000,1200", "1400,1600", "1800,2000", "2200", "2500"]


@pytest.mark.asyncio
@pytest.mark.parametrize("available, white", [("2025-02", 10), (None, 3)])
async def test_empty_month_tries_previous_month_before_all_time(available, white):
    svc = OpeningTierService()
    months = []

    async def respond(request):
        month = request.url.params.get("since")
        months.append(month)
        wins = white if month == available else 0
        return httpx.Response(200, json={"white": wins, "draws": 0, "black": 0, "moves": []})

    async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
        data = await svc._fetch_single(
            client, "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1",
            "1400,1600", "blitz", "2025-03-01", "2025-03-31",
        )
    assert data["white"] == white
    assert months[:2] == ["2025-03", "2025-02"]
    assert months[-1] == available
    if available is None:
        assert len(months) == opening_tier_service._MONTH_FALLBACK_STEPS + 2
