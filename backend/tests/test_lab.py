import asyncio
import shutil
import threading
from types import SimpleNamespace

import chess
import pytest
from fastapi import FastAPI, HTTPException, Request
from fastapi.testclient import TestClient

from app.api.routes import game_analysis
from app.api.routes.engine import PositionRequest, position_analysis, router
from app.api.routes.studies import StudyInput, _study_values
from app.ml.position_analysis import STOCKFISH_PATH, analyse_position, position_board
from app.ml.review_engine_pool import ReviewEnginePool
from app.shared.services.opening_search import search_openings


def test_engine_and_private_studies_reject_anonymous_requests():
    app = FastAPI()
    app.include_router(router)
    with TestClient(app) as client:
        assert client.post('/position', json={'fen': chess.STARTING_FEN}).status_code == 401
        assert client.get('/studies').status_code == 401
        assert client.post('/studies', json={'title': 'Private', 'pgn': '*', 'path': []}).status_code == 401


def test_disconnect_releases_the_user_slot_while_waiting_for_shared_engine_capacity(monkeypatch):
    async def run():
        async def disconnect():
            return {"type": "http.disconnect"}

        request = Request({
            "type": "http", "method": "POST", "path": "/position", "app": FastAPI(),
            "headers": [], "client": ("192.0.2.87", 12345), "query_string": b"",
        }, receive=disconnect)
        user = SimpleNamespace(id="lab-disconnect")
        capacity = asyncio.Semaphore(0)
        monkeypatch.setattr(game_analysis, "_analysis_sem", capacity)
        with pytest.raises(HTTPException) as caught:
            await position_analysis(request=request, payload=PositionRequest(fen=chess.STARTING_FEN), me=user)
        assert caught.value.status_code == 499

        # The user's next search must be able to run as soon as capacity returns.
        capacity.release()
        async with asyncio.timeout(1):
            async with game_analysis._analysis_execution_slot(game_analysis._resolve_requester_key(request, user)):
                assert capacity.locked()

    asyncio.run(run())


def test_disconnect_while_running_batch_stops_search_before_releasing_capacity(monkeypatch):
    from app.api.routes import engine
    from app.models.schemas import Platform

    stopped = threading.Event()

    async def games(*args):
        return [SimpleNamespace(pgn='1. e4 *', time_class='rapid')]

    def search(*, cancel, **kwargs):
        if cancel.wait(2):
            stopped.set()

    async def disconnect():
        return {"type": "http.disconnect"}

    async def run():
        monkeypatch.setattr(engine, "load_games", games)
        monkeypatch.setattr(engine, "analyze_games_sync", search)
        capacity = asyncio.Semaphore(1)
        monkeypatch.setattr(game_analysis, "_analysis_sem", capacity)
        request = Request({"type": "http", "client": ("192.0.2.86", 12345)}, receive=disconnect)
        with pytest.raises(HTTPException) as caught:
            await engine.get_move_quality(request, Platform.lichess, 'Abe', 'rapid', 2, 0.05)
        assert caught.value.status_code == 499 and stopped.is_set()
        assert not capacity.locked()
        assert game_analysis._resolve_requester_key(request, None) not in game_analysis._user_analysis_locks

    asyncio.run(run())


@pytest.mark.parametrize("moves", [
    "1. e4 e5 2. Ke6 *", "1. e4 {unfinished", "1. e4 e5 2.", "1. e4 *\n\n1. d4 *",
])
def test_batch_never_scores_a_partial_game_or_logs_the_private_board(moves, caplog):
    from app.ml.engine import analyze_game_sync

    class NoSearch:
        def analyse(self, *args, **kwargs):
            pytest.fail("invalid PGN sent to the engine")

    text = f'[White "PrivateFixture"]\n[Black "Other"]\n\n{moves}'
    game = SimpleNamespace(pgn=text, white="PrivateFixture", black="Other")
    assert analyze_game_sync(NoSearch(), game, "PrivateFixture", threading.Event()) == []
    assert "rnbqkbnr/" not in caplog.text and "PrivateFixture" not in caplog.text


@pytest.mark.parametrize("white,black,tags,expected", [
    ("Ann", "Anna", "", 2),
    ("Anna", "ANN", '[Black "site:Ann"]', 1),
    ("Anna", "Ann4", '[White "Anna"]', 0),
    ("ANN", "Ann", "", 0),
    ("Ann", "Other", '[Black "Ann"]', 0),
])
def test_batch_identifies_one_exact_provider_side_even_without_pgn_names(white, black, tags, expected):
    from app.ml.engine import analyze_game_sync

    class Evaluation:
        def analyse(self, board, *args, **kwargs):
            return {"score": chess.engine.PovScore(chess.engine.Cp(8), board.turn)}

    game = SimpleNamespace(pgn=f"{tags}\n\n1. e4 e5 2. Nf3 *", white=white, black=black)
    assert len(analyze_game_sync(Evaluation(), game, "ann", threading.Event())) == expected


@pytest.mark.parametrize("missing,expected_calls,expected_moves", [
    ({0}, [0, 2, 3], 1), ({1}, [0, 1, 2, 3], 1), ({0, 2}, [0, 2], 0),
])
def test_missing_engine_scores_do_not_become_even_or_perfect_moves(monkeypatch, missing, expected_calls, expected_moves):
    from contextlib import nullcontext
    from app.ml.move_classifier import analyze_games_sync

    calls = []

    class PartialScores:
        def analyse(self, board, *args, **kwargs):
            ply = len(board.move_stack)
            calls.append(ply)
            if ply in missing:
                return {}
            return {"score": chess.engine.PovScore(chess.engine.Cp(150 if ply == 0 else 0), chess.WHITE)}

    monkeypatch.setattr(chess.engine.SimpleEngine, "popen_uci", lambda _: nullcontext(PartialScores()))
    game = SimpleNamespace(pgn="1. e4 e5 2. Nf3 *", time_class="bullet", white="Abe", black="Other")
    stats = analyze_games_sync([game], "Abe", cancel=threading.Event())
    assert calls == expected_calls
    assert stats.games_analyzed == stats.total_moves == sum(c.count for c in stats.categories) == expected_moves
    assert stats.acpl == 0 and stats.accuracy == (100 if expected_moves else 0)


def test_disconnected_batch_does_not_start_a_second_search_or_game(monkeypatch):
    from app.ml.move_classifier import analyze_games_sync

    cancel = threading.Event()

    class OneSearch:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def analyse(self, *args, **kwargs):
            assert not cancel.is_set()
            cancel.set()
            return {}

    monkeypatch.setattr(chess.engine.SimpleEngine, 'popen_uci', lambda _: OneSearch())
    game = SimpleNamespace(pgn='[White "Abe"]\n\n1. e4 e5 *', time_class='bullet', white='Abe', black='Other')
    stats = analyze_games_sync([game, game], 'Abe', cancel=cancel)
    assert cancel.is_set() and stats.total_moves == stats.games_analyzed == 0


def test_study_thumbnail_follows_the_selected_variation_not_the_mainline():
    pgn = '1. e4 e5 ( 1... c5 {Sicilian} 2. Nf3 ( 2. Nc3 Nc6 ) ) 2. Nf3 *'
    saved = _study_values(StudyInput(title='Study', path=[0, 1, 1], pgn=pgn))
    expected = chess.Board()
    for move in ['e4', 'c5', 'Nc3']:
        expected.push_san(move)
    assert saved['fen'] == expected.fen()
    assert saved['variation_count'] == 2
    assert saved['annotation_count'] == 1
    with pytest.raises(HTTPException) as error:
        _study_values(StudyInput(title='Study', path=[0, 1, 2], pgn=pgn))
    assert error.value.status_code == 422


def test_study_keeps_original_carriage_returns_but_replays_past_line_comments():
    pgn = '[FEN "4k3/8/8/8/8/8/p7/4K3 b - - 0 34"]\r\r34... a1=N ; knight\r35. Kd2 *'
    saved = _study_values(StudyInput(title="Study", pgn=pgn, path=[0, 0]))
    assert saved["fen"] == "4k3/8/8/8/8/8/3K4/n7 b - - 1 35"
    assert saved["pgn"] == pgn


def test_study_custom_position_without_moves():
    fen = '4k3/8/8/8/8/8/p7/4K3 b - - 0 34'
    pgn = f'[SetUp "1"]\n[FEN "{fen}"]\n\n*'
    assert _study_values(StudyInput(title='Position', pgn=pgn, path=[]))['fen'] == fen


@pytest.mark.parametrize('result', ['1-0', '0-1', '1/2-1/2', '*'])
def test_study_accepts_empty_game_with_any_result(result):
    saved = _study_values(StudyInput(title='Empty', pgn=result, path=[]))
    assert saved['fen'] == chess.STARTING_FEN


@pytest.mark.parametrize("text", [
    "1. e4 {cut off", "1. e4 (1. d4", "1. e4 * e5", "broken *",
    '[SetUp "1"][FEN "4k3/8/8/8/8/8/p7/4K3 b - - 0 34"]\n\n*',
])
def test_incomplete_study_cannot_be_saved_as_the_valid_prefix(text):
    with pytest.raises(HTTPException) as error:
        _study_values(StudyInput(title="Study", pgn=text, path=[]))
    assert error.value.status_code == 422


def test_study_rejects_path_past_leaf():
    with pytest.raises(HTTPException) as error:
        _study_values(StudyInput(title='Study', pgn='1. e4 *', path=[0, 0]))
    assert error.value.status_code == 422


@pytest.mark.parametrize('fen', [
    '8/8/8/8/8/8/8/8 w - - 0 1',
    '4k3/8/8/8/8/4R3/8/4K3 w - - 0 1',
    '4k3/8/8/8/8/8/8/4K3 w K - 0 1',
    '4k3/8/8/8/8/8/8/4K3 w - - 0 999999999999',
])
def test_reject_invalid_positions_before_search(fen):
    with pytest.raises(ValueError):
        position_board(fen)


def test_opening_search_supports_named_variations_and_equivalent_move_orders():
    results = search_openings('Najdorf', 0, 10)['items']
    assert any('Sicilian' in row['name'] and 'Najdorf' in row['name'] for row in results)
    san = search_openings('1.e4 c5 2.Nf3', 0, 4)
    assert any(row['pgn'].startswith('1. e4 c5 2. Nf3') for row in san['items'])
    assert search_openings('e2e4 c7c5 g1f3', 0, 4) == san


def test_compact_uci_does_not_treat_the_next_b_file_move_as_promotion():
    expected = search_openings('1. e4 b6', 0, 10)
    assert expected['items'][0]['pgn'] == '1. e4 b6'
    assert search_openings('e2e4b7b6', 0, 10) == search_openings('e2e4 b7b6', 0, 10) == expected
    assert search_openings('e2e4b7b4', 0, 10) == {'items': [], 'total': 0}


def test_short_opening_pages_preserve_exact_prefix_and_substring_order():
    first = search_openings('e4', 0, 40)
    second = search_openings('e4', 40, 40)
    assert first['total'] == second['total'] > 80
    assert first['items'][0]['pgn'] == '1. e4'
    assert first['items'] + second['items'] == search_openings('e4', 0, 80)['items']
    assert search_openings('e4', first['total'], 40) == {'items': [], 'total': first['total']}


@pytest.mark.skipif(shutil.which(STOCKFISH_PATH) is None, reason='Stockfish not installed')
def test_multipv_is_legal_scored_from_white_and_reusable():
    board = chess.Board()
    for move in 'e4 e5 Nf3 d6 Bc4 Bg4 Nc3 g6 Nxe5 Bxd1'.split():
        board.push_san(move)
    pool = ReviewEnginePool(10)
    try:
        for position, mate in [(board, 2), (board.mirror(), -2)]:
            result = analyse_position(position, threading.Event(), pool)
            assert result['lines'][0]['mate'] == mate
            assert len({row['moves'][0] for row in result['lines']}) == 3
            for row in result['lines']:
                line = position.copy()
                for move in row['moves']:
                    line.push_san(move)
        assert pool.reused_count == 1
    finally:
        pool.close()
