import shutil

import chess
import chess.engine
import pytest

from app.ml.game_analyzer import STOCKFISH_PATH
from app.ml.review_engine import ReviewEngine, _parse_review_info


def _semantic_info(info):
    if not all(key in info for key in ('pv', 'depth', 'score', 'wdl')) or not info['pv']:
        return None
    return (info['depth'], info.get('multipv', 1), info['score'], info['wdl'],
            tuple(info['pv']), info.get('nodes'), bool(info.get('lowerbound')),
            bool(info.get('upperbound')))


def test_deferred_pv_retains_legal_prefix_and_later_wdl():
    board = chess.Board()
    line = ('depth 6 multipv 1 score cp 25 nodes 120 pv e2e4 e7e5 e4e6 '
            'wdl 120 760 120')
    original = chess.engine._parse_uci_info(line, board)
    deferred = _parse_review_info(line, board)
    assert _semantic_info(deferred) == _semantic_info(original)
    assert [move.uci() for move in deferred['pv']] == ['e2e4', 'e7e5']
    assert board == chess.Board()
    invalid = _parse_review_info('depth 6 score cp 10 wdl 100 800 100 pv e2e5', board)
    assert not invalid.get('pv')


@pytest.mark.skipif(shutil.which(STOCKFISH_PATH) is None, reason='Stockfish is not installed')
@pytest.mark.parametrize(('fen', 'roots'), [
    (chess.STARTING_FEN, None),
    ('r3k2r/ppp2ppp/8/8/8/8/PPP2PPP/R3K2R w KQkq - 0 1', ('e1g1', 'e1c1')),
    ('4k3/P7/8/8/8/8/7p/4K3 w - - 0 1', ('a7a8q', 'a7a8n')),
])
def test_review_collector_matches_all_ordinary_uci_iterations(fen, roots):
    board = chess.Board(fen)
    root_moves = [board.parse_uci(move) for move in roots] if roots else None
    multipv = len(root_moves) if root_moves else 3
    limit = chess.engine.Limit(depth=7, nodes=20_000)
    options = {'Threads': 1, 'Hash': 16, 'UCI_ShowWDL': True}
    with chess.engine.SimpleEngine.popen_uci(STOCKFISH_PATH) as ordinary, ReviewEngine.popen_uci(STOCKFISH_PATH) as review:
        ordinary.configure(options)
        review.configure(options)
        with ordinary.analysis(board, limit, multipv=multipv, root_moves=root_moves, game=object()) as stream:
            expected = [entry for info in stream if (entry := _semantic_info(info)) is not None]
        actual = []

        def receive(info):
            if (entry := _semantic_info(info)) is not None:
                actual.append(entry)
            return False

        review.collect_pv_infos(board, limit, multipv=multipv, game=object(),
                                 root_moves=root_moves, on_info=receive)
    assert expected and actual == expected
    assert board.fen() == fen


@pytest.mark.skipif(shutil.which(STOCKFISH_PATH) is None, reason='Stockfish is not installed')
def test_early_stop_and_callback_error_leave_engine_ready_for_an_independent_search():
    board = chess.Board()
    options = {'Threads': 1, 'Hash': 16, 'UCI_ShowWDL': True}
    with ReviewEngine.popen_uci(STOCKFISH_PATH) as engine:
        engine.configure(options)
        seen = []

        def stop(info):
            if (entry := _semantic_info(info)) is not None:
                seen.append(entry)
                return entry[0] == 4 and entry[1] == 2 and not entry[-1] and not entry[-2]
            return False

        limit = chess.engine.Limit(depth=10, nodes=50_000)
        engine.collect_pv_infos(board, limit, multipv=2, game=object(),
                                root_moves=None, on_info=stop)
        assert seen[-1][0:2] == (4, 2)
        assert max(entry[0] for entry in seen) == 4

        def fail(info):
            if _semantic_info(info) is not None:
                raise ValueError('consumer failed')
            return False

        with pytest.raises(ValueError, match='consumer failed'):
            engine.collect_pv_infos(board, limit, multipv=2, game=object(),
                                    root_moves=None, on_info=fail)
        engine.ping()
        actual = []
        engine.collect_pv_infos(board, chess.engine.Limit(depth=5), multipv=2,
                                game=object(), root_moves=None,
                                on_info=lambda info: (actual.append(_semantic_info(info)) or False))
        actual = [entry for entry in actual if entry is not None]
        with engine.analysis(board, chess.engine.Limit(depth=5), multipv=2, game=object()) as stream:
            expected = [entry for info in stream if (entry := _semantic_info(info)) is not None]
        assert actual == expected
        assert {entry[1] for entry in actual if entry[0] == 5} == {1, 2}
