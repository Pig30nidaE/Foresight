import asyncio
import json
import os
import shutil
import sys
import tempfile
import threading
import time

import chess
import pytest
from pydantic import ValidationError
from starlette.requests import Request

import app.api.routes.game_analysis as game_analysis
from app.ml.game_analyzer import STOCKFISH_PATH, analyze_game_streaming
from app.ml.review_engine import ReviewEngine
from app.ml.review_engine_pool import ReviewEnginePool, review_engine_key


PGN = '''[Event "Local review fixture"]
[White "White"]
[Black "Black"]
[ECO "A00"]
[Opening "Uncommon Opening"]

1. f3 e5 2. g4 Qh4# 0-1
'''


class DummyUser:
    def __init__(self, user_id=None):
        self.id = user_id


def _make_request(ip: str = "127.0.0.1") -> Request:
    scope = {
        "type": "http", "http_version": "1.1", "method": "POST", "scheme": "http",
        "path": "/", "raw_path": b"/", "query_string": b"", "headers": [],
        "client": (ip, 12345), "server": ("testserver", 80),
    }

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    return Request(scope, receive=receive)


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture(autouse=True)
def clear_user_slots(monkeypatch):
    monkeypatch.setattr(game_analysis, "_user_slot_map_lock", asyncio.Lock())
    monkeypatch.setattr(game_analysis, "_analysis_sem", asyncio.Semaphore(1))
    game_analysis._user_analysis_locks.clear()
    game_analysis._user_analysis_refcounts.clear()
    with game_analysis._cache_lock:
        game_analysis._analysis_stream_cache.clear()


async def _events(game_req, user=None):
    response = await game_analysis.analyze_game_stream(_make_request(), game_req, user or DummyUser("u1"))
    return [json.loads(chunk[6:]) async for chunk in response.body_iterator if chunk.startswith("data: ")]


def test_resolve_requester_key_prefers_user_identity():
    req = _make_request("1.2.3.4")
    assert game_analysis._resolve_requester_key(req, DummyUser("same")) == game_analysis._resolve_requester_key(_make_request("5.6.7.8"), DummyUser("same"))
    assert game_analysis._resolve_requester_key(req, DummyUser("other")) != game_analysis._resolve_requester_key(req, DummyUser("same"))


def test_cache_identity_includes_pgn_depth_and_policy(monkeypatch):
    key = game_analysis._cache_key("g1", PGN, 12)
    assert key != game_analysis._cache_key("g1", PGN.replace('"White"', '"Other"'), 12)
    assert key != game_analysis._cache_key("g1", PGN, 18)
    monkeypatch.setattr(game_analysis.settings, "STOCKFISH_REVIEW_WORKERS", game_analysis.settings.STOCKFISH_REVIEW_WORKERS + 1)
    assert key != game_analysis._cache_key("g1", PGN, 12)
    key = game_analysis._cache_key("g1", PGN, 12)
    monkeypatch.setattr(game_analysis.settings, "STOCKFISH_REVIEW_MAX_NODES", 10_000)
    assert key != game_analysis._cache_key("g1", PGN, 12)
    key = game_analysis._cache_key("g1", PGN, 12)
    monkeypatch.setattr(game_analysis, "REVIEW_POLICY_VERSION", "previous-policy")
    assert key != game_analysis._cache_key("g1", PGN, 12)


def test_review_rejects_unsupported_depth():
    with pytest.raises(ValidationError):
        game_analysis.GameAnalysisRequest(pgn=PGN, stockfish_depth=100)


@pytest.mark.parametrize("field,value", [
    ("pgn", " \t\n"), ("pgn", "1. e4 {\x00} *"), ("game_id", "a\x00b"),
    ("review_proof", "a\x00b"), ("review_proof", "\udfff"), ("pgn", "1. e4 {\udfff} *"),
    ("stockfish_depth", 17.7),
])
def test_invalid_review_fields_fail_before_queueing(field, value):
    with pytest.raises(ValidationError) as exc:
        game_analysis.GameAnalysisRequest.model_validate({"pgn": PGN, **{field: value}})
    assert exc.value.errors()[0]["loc"] == (field,)


@pytest.mark.anyio
@pytest.mark.parametrize("pgn", [
    "not a game", "1. e4 {cut", "1. e4 e5 2. Nf", "1. e4 e5 2.",
    "1. e4 (1. d4", "1. e4 e5 (1... c5 2. e7) *", "1. e4 *\n\n1. d4 *",
    '[FEN "private-position"]\n\n1. e4 *',
    '[White "private-position"] 1. e4 *', '[White "A"][Black "B"]\n\n1. e4 *',
])
async def test_invalid_pgn_not_cached(pgn, caplog):
    request = game_analysis.GameAnalysisRequest(pgn=pgn, game_id="invalid")
    events = await _events(request)
    assert [event["type"] for event in events] == ["queued", "error"]
    assert "private-position" not in events[-1]["message"] and "private-position" not in caplog.text
    assert not game_analysis._analysis_stream_cache


@pytest.mark.anyio
@pytest.mark.skipif(not (shutil.which(STOCKFISH_PATH) or os.path.isfile(STOCKFISH_PATH)), reason="Stockfish is not installed")
async def test_free_two_pass_review_and_final_only_cache_replay():
    request = game_analysis.GameAnalysisRequest(pgn=PGN, game_id="g1", stockfish_depth=12)
    user = DummyUser("u1")  # a review requires no ticket field, charge or reward
    events = await _events(request, user)
    assert [event["type"] for event in events] == [
        "queued", "init", "phase", *(["move"] * 4), "preview_complete",
        "phase", *(["move"] * 4), "complete",
    ]
    preview, final = events[7], events[-1]
    assert events[2] == {"type": "phase", "phase": "preview", "depth": 8}
    assert events[8] == {"type": "phase", "phase": "refining", "depth": 12}
    assert preview["depth"] == 8 and final["depth"] == 12
    assert final["engine"] == preview["engine"]
    assert final["wdl_model"] == "stockfish-native"
    assert final["policy_version"] == game_analysis.REVIEW_POLICY_VERSION
    assert final["nodes_budget"] >= preview["nodes_budget"]
    assert final["opening"]["eco"] == "A00" and final["opening"]["name"] == "Uncommon Opening"
    for phase_moves in (events[3:7], events[9:13]):
        assert [event["data"]["halfmove"] for event in phase_moves] == [0, 1, 2, 3]
        for event in phase_moves:
            move = event["data"]
            for line in move["top_moves"] + ([move["played"]] if move["played"] else []):
                board = chess.Board(move["fen_before"])
                assert line["pv"][0] == line["uci"]
                for uci in line["pv"]:
                    board.push_uci(uci)
            assert move["played"]["uci"] == move["uci"]
            assert isinstance(move["refined"], bool)
            if move["tier"] is not None:
                assert move["quality_loss"] >= move["expected_score_loss"]
        mating = phase_moves[-1]["data"]
        assert mating["played"]["mate"] == 1 and mating["played"]["cp"] is None
        assert mating["expected_score_loss"] == 0
        assert mating["quality_loss"] == 0
        assert chess.Board(mating["fen_after"]).is_checkmate()
    cached = await _events(request, DummyUser("u2"))
    assert cached == events[:2] + events[8:]
    grades = {"brilliant", "great", "best", "excellent", "good", "inaccuracy",
              "mistake", "miss", "blunder", "book", "forced"}
    for summary in (preview, final):
        for player in (summary["white"], summary["black"]):
            assert player["tier_counts"].keys() == player["tier_percentages"].keys() == grades
            assert sum(player["tier_counts"].values()) + player["unclassified_moves"] == player["total_moves"]


@pytest.mark.skipif(not (shutil.which(STOCKFISH_PATH) or os.path.isfile(STOCKFISH_PATH)), reason="Stockfish is not installed")
def test_parallel_review_preserves_order_repeatability_and_cancellation(monkeypatch):
    monkeypatch.setattr(game_analysis.settings, "STOCKFISH_REVIEW_WORKERS", 4)
    monkeypatch.setattr(game_analysis.settings, "STOCKFISH_REVIEW_MAX_NODES", 20_000)
    pgn = "1. e4 e5 2. Nf3 Nc6 3. Bc4 Nf6 4. d3 Bc5 5. Nc3 d6 *"

    def review():
        phases = []
        events = []
        result = analyze_game_streaming(pgn, on_phase=lambda phase, _: phases.append(phase), on_move=events.append)
        assert result is not None
        assert phases == ["preview", "refining"]
        assert [m["halfmove"] for m in events] == list(range(10)) * 2
        assert result.white_analysis.total_moves + result.black_analysis.total_moves == 10
        return events

    parallel = review()
    monkeypatch.setattr(game_analysis.settings, "STOCKFISH_REVIEW_WORKERS", 1)
    assert review() == parallel
    monkeypatch.setattr(game_analysis.settings, "STOCKFISH_REVIEW_WORKERS", 4)
    assert review() == parallel
    stop = threading.Event()
    emitted = []
    phases = []

    def cancel_on_first(move):
        emitted.append(move)
        stop.set()

    assert analyze_game_streaming(pgn, on_phase=lambda phase, _: phases.append(phase),
                                  on_move=cancel_on_first, cancel_event=stop) is None
    assert phases == ["preview"] and [m["halfmove"] for m in emitted] == [0]


@pytest.mark.anyio
@pytest.mark.skipif(not (shutil.which(STOCKFISH_PATH) or os.path.isfile(STOCKFISH_PATH)), reason="Stockfish is not installed")
async def test_distinct_uncached_reviews_reuse_processes_without_reusing_results(monkeypatch):
    monkeypatch.setattr(game_analysis.settings, "STOCKFISH_REVIEW_WORKERS", 2)
    monkeypatch.setattr(game_analysis.settings, "STOCKFISH_REVIEW_MAX_NODES", 20_000)
    capacity = min(2, max(1, (os.cpu_count() or 1) // game_analysis.settings.STOCKFISH_THREADS))
    pool = ReviewEnginePool(30)
    monkeypatch.setattr(game_analysis, "_review_engines", pool)
    other = game_analysis.GameAnalysisRequest(pgn="1. e4 e5 2. Nf3 Nc6 *", game_id="other")
    try:
        first = await _events(game_analysis.GameAnalysisRequest(pgn=PGN, game_id="first"))
        assert first[-1]["type"] == "complete" and pool.reused_count == 0
        second = await _events(other)
        assert second[-1]["type"] == "complete" and pool.reused_count == capacity
        cold = []
        result = analyze_game_streaming(other.pgn, on_move=cold.append)
        assert result is not None
        assert [event["data"] for event in second if event["type"] == "move"] == cold

        stop = threading.Event()
        assert analyze_game_streaming(other.pgn, on_move=lambda _: stop.set(),
                                      cancel_event=stop, engine_pool=pool) is None
        key = review_engine_key(STOCKFISH_PATH, game_analysis.settings.STOCKFISH_THREADS,
                                game_analysis.settings.STOCKFISH_HASH_MB, capacity)
        assert pool.take(key, capacity) == []
    finally:
        pool.close()


@pytest.mark.skipif(sys.platform != "darwin" or os.uname().machine != "arm64",
                    reason="Private NNUE mappings are specific to Apple Silicon")
@pytest.mark.skipif(not (shutil.which(STOCKFISH_PATH) or os.path.isfile(STOCKFISH_PATH)), reason="Stockfish is not installed")
def test_private_network_directory_is_removed_after_review_and_cancellation(monkeypatch, tmp_path):
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    monkeypatch.setattr(game_analysis.settings, "STOCKFISH_REVIEW_WORKERS", 2)
    monkeypatch.setattr(game_analysis.settings, "STOCKFISH_REVIEW_MAX_NODES", 20_000)
    pool = ReviewEnginePool(30)
    try:
        directories = []

        def during_preview(_):
            directories.extend(tmp_path.iterdir())
            assert len(directories) == 1
            assert directories[0].is_dir() and directories[0].stat().st_mode & 0o777 == 0o700

        moves = []
        assert analyze_game_streaming(PGN, engine_pool=pool, on_move=moves.append,
                                      on_preview=during_preview) is not None
        assert not directories[0].exists()
        again = []
        assert analyze_game_streaming(PGN, engine_pool=pool, on_move=again.append) is not None
        assert again == moves and not list(tmp_path.iterdir())

        stop = threading.Event()
        assert analyze_game_streaming(PGN, on_move=lambda _: stop.set(), cancel_event=stop) is None
        assert not list(tmp_path.iterdir())
    finally:
        pool.close()


@pytest.mark.skipif(not (shutil.which(STOCKFISH_PATH) or os.path.isfile(STOCKFISH_PATH)), reason="Stockfish is not installed")
def test_idle_pool_expires_and_closes_incompatible_or_returned_engines():
    key = review_engine_key(STOCKFISH_PATH, 1, 1, 1)
    other = review_engine_key(STOCKFISH_PATH, 1, 2, 1)
    pool = ReviewEnginePool(30)
    try:
        engine = ReviewEngine.popen_uci(STOCKFISH_PATH)
        pool.release(key, [engine], 1)
        assert pool.take(other, 1) == []
        engine.returncode.result(timeout=5)
        pool.close()

        engine = ReviewEngine.popen_uci(STOCKFISH_PATH)
        pool.release(key, [engine], 1)
        engine.returncode.result(timeout=5)
    finally:
        pool.close()

    expiring = ReviewEnginePool(0.05)
    try:
        engine = ReviewEngine.popen_uci(STOCKFISH_PATH)
        expiring.release(key, [engine], 1)
        engine.returncode.result(timeout=5)
        assert expiring.take(key, 1) == []
    finally:
        expiring.close()


@pytest.mark.anyio
async def test_cancellation_stops_worker_before_releasing_slot(monkeypatch):
    completed = []

    def worker(publish, request, cache_key, cancel):
        event = {"type": "init", "total_moves": 1}
        publish(event, json.dumps(event))
        completed.append(cancel.wait(2))

    monkeypatch.setattr(game_analysis, "_run_analysis", worker)
    response = await game_analysis.analyze_game_stream(_make_request(), game_analysis.GameAnalysisRequest(pgn=PGN), DummyUser("u1"))
    iterator = response.body_iterator
    assert json.loads((await anext(iterator))[6:])["type"] == "queued"
    assert json.loads((await anext(iterator))[6:])["type"] == "init"
    await iterator.aclose()
    assert completed == [True]
    assert not game_analysis._user_analysis_locks
    async with asyncio.timeout(1):
        async with game_analysis._analysis_execution_slot("another-user"):
            pass


@pytest.mark.anyio
async def test_waiting_review_can_be_cancelled(monkeypatch):
    called = []
    monkeypatch.setattr(game_analysis, "_run_analysis", lambda *args: called.append(True))
    async with game_analysis._analysis_execution_slot("another-user"):
        response = await game_analysis.analyze_game_stream(_make_request(), game_analysis.GameAnalysisRequest(pgn=PGN), DummyUser("u1"))
        iterator = response.body_iterator
        assert json.loads((await anext(iterator))[6:])["type"] == "queued"
        assert (await anext(iterator)).startswith(": keepalive")
        await iterator.aclose()
    assert called == [] and not game_analysis._user_analysis_locks


@pytest.mark.anyio
async def test_queued_review_reuses_completed_frames_without_splitting_player_names(monkeypatch):
    request = game_analysis.GameAnalysisRequest(pgn=PGN, game_id="g1", stockfish_depth=12)
    calls = []
    monkeypatch.setattr(game_analysis, "_run_analysis", lambda *args: calls.append(True))
    events = [
        {"type": "init", "white": "백\n백", "black": "흑\u2028흑"},
        {"type": "phase", "phase": "refining", "depth": 12},
        {"type": "complete", "game_id": "g1"},
    ]
    async with game_analysis._analysis_execution_slot("another-user"):
        response = await game_analysis.analyze_game_stream(_make_request(), request, DummyUser("u1"))
        iterator = response.body_iterator
        assert json.loads((await anext(iterator))[6:]) == {"type": "queued"}
        assert (await anext(iterator)).startswith(": keepalive")
        entry = game_analysis._StreamCacheEntry([json.dumps(event, ensure_ascii=False) for event in events])
        game_analysis._cache_set(game_analysis._cache_key("g1", PGN, 12), entry)
    assert [json.loads(chunk[6:]) async for chunk in iterator if chunk.startswith("data: ")] == events
    assert not calls


@pytest.mark.anyio
async def test_analysis_execution_slot_serializes_same_user(monkeypatch):
    monkeypatch.setattr(game_analysis, "_analysis_sem", None)
    events = []

    async def worker(tag: str):
        async with game_analysis._analysis_execution_slot("user:fixed"):
            events.append((tag, "enter"))
            await asyncio.sleep(0.01)
            events.append((tag, "exit"))

    await asyncio.gather(worker("a"), worker("b"))
    assert events == [("a", "enter"), ("a", "exit"), ("b", "enter"), ("b", "exit")]


@pytest.mark.anyio
async def test_analysis_execution_slot_allows_parallel_for_different_users(monkeypatch):
    monkeypatch.setattr(game_analysis, "_analysis_sem", asyncio.Semaphore(2))
    events = []

    async def worker(user_key: str):
        async with game_analysis._analysis_execution_slot(user_key):
            events.append(("enter", time.monotonic()))
            await asyncio.sleep(0.01)
            events.append(("exit", time.monotonic()))

    await asyncio.gather(worker("user:A"), worker("user:B"))
    assert [phase for phase, _ in events] == ["enter", "enter", "exit", "exit"]
