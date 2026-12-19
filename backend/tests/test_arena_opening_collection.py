"""Operator collection is independent of both random draws and tier cache writes."""

import json

import chess
import httpx
import pytest

from app.features.arena import opening_pool
from app.features.opening_tier.services import opening_tier_service as tiers
from app.shared.services import opening_db


@pytest.fixture
def catalog(monkeypatch, tmp_path):
    monkeypatch.setattr(opening_pool, "PUBLISHED_PATH", tmp_path / "cache" / "popular_top30.json")
    monkeypatch.setattr(tiers, "CATALOG_REQUEST_DELAY", 0)
    monkeypatch.setattr(tiers, "_compute_date_range", lambda: ("2026-04-01", "2026-04-30"))
    monkeypatch.setattr(tiers.settings, "LICHESS_API_TOKEN", "")
    rows = [{key: item[key] for key in ("eco", "name", "moves")} for item in opening_pool.popular_top30()]
    # A transposition of the Slav position must not add a second observation.
    rows.append({"eco": "D10", "name": "Slav", "moves": ["d2d4", "c7c6", "c2c4", "d7d5"]})
    rows.append({"eco": "B00", "name": "King's Pawn Game", "moves": ["e2e4"]})
    monkeypatch.setattr(tiers, "OPENINGS_CATALOG", rows)
    return rows


@pytest.mark.asyncio
async def test_publish_replaces_ranks_without_restarting_or_counting_an_epd_twice(catalog, monkeypatch):
    seen = set()
    after_e4 = chess.Board()
    after_e4.push_uci("e2e4")

    async def explorer(self, request, **kwargs):
        query = request.url.params
        assert query["since"] == query["until"] == "2026-04"
        assert set(query["speeds"].split(",")) == {"bullet", "blitz", "rapid", "classical"}
        assert query["ratings"] == "1000,1200,1400,1600,1800,2000,2200,2500"
        epd = query["fen"]
        assert epd not in seen
        seen.add(epd)
        wins = 500 if epd == after_e4.epd() else 100
        return httpx.Response(200, json={"white": wins, "draws": 15, "black": 50}, request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", explorer)
    previous = opening_pool.popular_top30()
    summary = await tiers.collect_popular_openings()
    assert summary == {"since": "2026-04-01", "until": "2026-04-30", "count": 30}
    pool = opening_pool.popular_top30()
    assert len(pool) == 30 and pool != previous
    assert pool[0]["moves"] == ["e2e4"] and pool[0]["games"] == 565
    assert all(item["games"] == 165 for item in pool[1:])
    monkeypatch.setattr(opening_pool.random, "choice", lambda options: options[0])
    moves, draw = opening_pool.draw_opening()
    assert moves[0] == "e2e4" and draw["eco"] == "B00" and draw["rank"] == 1
    assert draw["since"] == summary["since"] and draw["until"] == summary["until"]


@pytest.mark.asyncio
@pytest.mark.parametrize("failure", ["late_http_error", "invalid_counts", "insufficient_sample"])
async def test_failed_refresh_leaves_last_publication_drawable(catalog, monkeypatch, failure):
    calls = 0

    async def explorer(self, request, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 31 and failure == "late_http_error":
            return httpx.Response(503, request=request)
        if calls == 31 and failure == "invalid_counts":
            return httpx.Response(200, json={"white": 10, "draws": -1, "black": 10}, request=request)
        games = 0 if calls > 29 and failure == "insufficient_sample" else 100
        return httpx.Response(200, json={"white": games, "draws": 0, "black": 0}, request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", explorer)
    opening_pool.PUBLISHED_PATH.parent.mkdir()
    opening_pool.PUBLISHED_PATH.write_bytes(opening_pool._SNAPSHOT.read_bytes())
    published = opening_pool.popular_top30()
    monkeypatch.setattr(opening_pool, "_SNAPSHOT", opening_pool.PUBLISHED_PATH.with_name("missing.json"))
    with pytest.raises(RuntimeError, match="Opening collection failed"):
        await tiers.collect_popular_openings()
    assert opening_pool.popular_top30() == published


def test_invalid_publication_keeps_last_good_pool(catalog):
    path = opening_pool.PUBLISHED_PATH
    path.parent.mkdir()
    path.write_bytes(opening_pool._SNAPSHOT.read_bytes())
    previous = opening_pool.popular_top30()
    path.write_text("{")
    assert opening_pool.popular_top30() == previous
    replacement = json.loads(opening_pool._SNAPSHOT.read_text())
    replacement["openings"][0]["games"] += 1
    path.write_text(json.dumps(replacement))
    assert opening_pool.popular_top30()[0]["games"] == previous[0]["games"] + 1


@pytest.mark.parametrize("change", [
    {"name": " "}, {"eco": "???"}, {"games": True}, {"games": -1}, {"moves": "e2e4"},
    {"moves": ["e2e5"]}, {"moves": ["0000"]}, {"moves": ["f2f3", "e7e5", "g2g4", "d8h4"]},
    {"moves": ["e2e4", "e7e5"]}, {},
])
def test_malformed_thirtieth_rank_does_not_displace_a_valid_publication(catalog, change):
    path = opening_pool.PUBLISHED_PATH
    path.parent.mkdir()
    snapshot = json.loads(opening_pool._SNAPSHOT.read_text())
    snapshot["openings"][0]["games"] += 1000
    path.write_text(json.dumps(snapshot))
    previous = opening_pool.popular_top30()
    assert previous[0]["games"] == snapshot["openings"][0]["games"]

    last = snapshot["openings"][-1]
    if change:
        last.update(change)
    else:
        del last["name"]
    path.write_text(json.dumps(snapshot))
    assert opening_pool.popular_top30() == previous


def test_an_invalid_publication_period_does_not_reach_the_draw(catalog):
    path = opening_pool.PUBLISHED_PATH
    path.parent.mkdir()
    snapshot = json.loads(opening_pool._SNAPSHOT.read_text())
    snapshot.update(since="2026-04-01", until="2026-03-31")
    path.write_text(json.dumps(snapshot))
    _, draw = opening_pool.draw_opening()
    assert (draw["since"], draw["until"]) == ("2026-03-01", "2026-03-31")


def test_invalid_publication_on_start_uses_bundled_pool(catalog):
    path = opening_pool.PUBLISHED_PATH
    path.parent.mkdir()
    path.write_text("{")
    assert len(opening_pool.popular_top30()) == 30


@pytest.mark.asyncio
async def test_invalid_local_book_can_be_reloaded(tmp_path, monkeypatch):
    row = opening_db.cached_rows()[0]
    path = tmp_path / "eco_book.json"
    path.write_text(json.dumps({"rows": [row, {**row, "pgn": "1. invalid"}]}))
    monkeypatch.setattr(opening_db, "_BOOK_PATH", path)
    for index in ("_by_eco", "_by_epd", "_book_parent"):
        monkeypatch.setattr(opening_db, index, {})
    opening_db.cached_rows.cache_clear()
    try:
        assert await opening_db.load_opening_db() == 0
        assert not opening_db.is_loaded()
        path.write_text(json.dumps({"rows": [row]}))
        assert await opening_db.load_opening_db() == 1
        assert opening_db.get_name_by_eco(row["eco"]) == row["name"]
    finally:
        opening_db.cached_rows.cache_clear()


@pytest.mark.asyncio
async def test_local_book_identifies_positions_without_network(monkeypatch):
    async def forbid_network(*args, **kwargs):
        pytest.fail("loading the ECO book must not contact a provider")

    monkeypatch.setattr(httpx.AsyncClient, "send", forbid_network)
    for index in ("_by_eco", "_by_epd", "_book_parent"):
        monkeypatch.setattr(opening_db, index, {})
    await opening_db.load_opening_db()
    board = chess.Board()
    board.push_san("e4")
    board.push_san("c5")
    assert opening_db.get_entry_by_epd(board.fen())["eco"] == "B20"
    assert opening_db.get_name_by_eco("B20") == "Sicilian Defense"
