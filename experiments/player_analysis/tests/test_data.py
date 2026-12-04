import io
import json
from dataclasses import replace
from urllib.error import HTTPError

import chess
import pytest

from experiments.player_analysis import data


def raw(moves, *, headers='', **kwargs):
    return {'url': 'https://www.chess.com/game/live/123', 'rules': 'chess',
            'white': {'username': 'Alice', 'rating': 1234},
            'black': {'username': 'Bob', 'rating': 1300}, 'time_control': '60+2',
            'pgn': '[Result "1-0"]\n[UTCDate "2022.09.01"]\n[UTCTime "23:59:59"]\n' + headers + '\n' + moves,
            **kwargs}


def normalized(moves, **kwargs):
    return data.normalize_game(raw(moves, **kwargs), 'chess.com:archive', 'salt')


def test_clock_missing_reappearance_decimal_conflict_and_negative():
    game, moves = normalized('1. e4 {[%clk 0:01:01.5] [%emt 0:00:00.5]} e5 {[%clk 0:00:50]} 2. Nf3 Nc6 3. Bc4 {[%clk 0:00:59]} Nf6 4. d3 {[%clk 0:01:04] [%emt 0:00:01]} 1-0')
    assert game.status == 'ok'
    assert moves[0].clock_before == 60 and moves[0].elapsed_seconds == .5
    assert moves[2].clock_before == 61.5 and moves[2].clock_after is None
    assert moves[4].clock_before is None and moves[4].elapsed_seconds is None
    assert moves[6].clock_before == 59 and moves[6].elapsed_seconds == -3
    assert moves[6].clock_status == 'inconsistent'
    assert 'negative_elapsed_ply_7' in game.issues
    assert 'elapsed_annotation_conflict_ply_7' in game.issues
    assert game.started_at == '2022-09-01T23:59:59Z'
    assert game.white_rating == 1234 and game.white != 'Alice'


def test_inconsistent_after_is_not_next_before_until_clock_reappears():
    _, decisions = normalized('1. e4 {[%clk 0:01:05]} e5 2. Nf3 {[%clk 0:00:55]} Nc6 3. Bc4 {[%clk 0:00:50]} 1-0')
    assert decisions[0].clock_before == 60
    assert decisions[0].clock_after == 65 and decisions[0].elapsed_seconds == -3
    assert decisions[0].clock_status == 'inconsistent'
    assert decisions[2].clock_before is None and decisions[2].clock_after == 55
    assert decisions[4].clock_before == 55 and decisions[4].elapsed_seconds == 7


def test_custom_black_start_promotion_and_unknown_rule():
    game, decisions = normalized('1... a1=Q+ 1-0', headers='[SetUp "1"]\n[FEN "7k/8/8/8/8/8/p7/7K b - - 0 1"]\n')
    assert decisions[0].color == 'black' and decisions[0].actual_uci == 'a2a1q'
    assert decisions[0].clock_before is None
    assert game.initial_fen.split()[1] == 'b'
    game, decisions = data.normalize_game(raw('1. e4 {[%clk 0:00:50]} 1-0'), 'other', 'salt')
    assert game.clock_rule == 'unknown_or_complex'
    assert decisions[0].clock_after == 50 and decisions[0].elapsed_seconds is None


def test_emt_only_and_complex_clock_preserve_explicit_elapsed():
    game, decisions = normalized('1. e4 {[%emt 0:00:01.25] [%clk 0:00:50]} 1-0', time_control='40/7200:3600')
    assert game.clock_rule == 'unknown_or_complex'
    assert decisions[0].clock_before is None and decisions[0].clock_after == 50
    assert decisions[0].elapsed_seconds == 1.25
    assert decisions[0].clock_status == 'annotated' and decisions[0].clock_source == 'pgn_emt'
    _, decisions = normalized('1. e4 {[%emt 0:00:00.75]} 1-0')
    assert decisions[0].elapsed_seconds == .75
    assert decisions[0].clock_status == 'annotated'


def test_en_passant_castling_and_repetition_history():
    game, decisions = normalized('1. e4 a6 2. e5 d5 3. exd6 cxd6 4. Nf3 Nf6 5. Be2 e6 6. O-O Be7 7. Re1 O-O 8. Bf1 Re8 9. Be2 Bf8 10. Bf1 Be7 1-0')
    assert game.status == 'ok'
    assert game.moves[4] == 'e5d6' and game.moves[10] == 'e1g1'
    board = chess.Board(game.initial_fen)
    for decision in decisions:
        assert board.fen(en_passant='fen') == decision.before_fen
        board.push_uci(decision.actual_uci)
    assert len(board.move_stack) == len(game.moves)


@pytest.mark.parametrize("moves", [
    "1. e4 d5 2. Bb5+ c6 3. Bxc6+ bxc6 1-0",
    "1. e4 e5 2. Qh5 Nc6 3. Bc4 Nf6 4. Qxf7# 1-0",
])
def test_legal_check_and_mate_suffixes_are_not_garbage(moves):
    game, decisions = normalized(moves)
    assert game.status == "ok" and game.result == "1-0"
    assert "unrecognized_movetext" not in game.issues
    assert decisions[-1].actual_uci == ("b7c6" if "Bb5+" in moves else "h5f7")


def test_partial_illegal_unknown_and_variant():
    game, decisions = normalized('1. e4 e5 2. e4 1-0')
    assert game.status == 'partial' and game.result == '*'
    assert [d.actual_uci for d in decisions] == ['e2e4', 'e7e5']
    game, _ = normalized('1. e4 *')
    assert game.status == 'partial' and game.result == '*'
    game, _ = normalized('1. e4 garbage e5 1-0')
    assert game.status == 'partial' and 'unrecognized_movetext' in game.issues
    game, decisions = normalized('1. e4 1-0', rules='chess960')
    assert game.status == 'excluded' and not decisions


def test_same_id_revision_and_archive(tmp_path):
    one = raw('1. e4 1-0')
    two = raw('1. d4 1-0')
    path = tmp_path / 'archive.json'
    path.write_text(json.dumps({'games': [one, two]}))
    (a, _), (b, _) = list(data.normalize_archive(path, 'salt'))
    assert a.source_game_id == b.source_game_id and a.revision_id != b.revision_id
    assert a.pgn_sha256 != b.pgn_sha256


def test_split_heldout_case_study_conflicts_and_cutoffs():
    game, _ = normalized('1. e4 1-0')
    game = replace(game, ended_at='2022-09-02T00:30:00Z')
    roles = {game.white: 'train', game.black: 'test'}
    entry = data.build_split_manifest([game], roles, {game.black: '2022-10-01T00:00:00Z'})['games'][0]
    assert entry['partition'] == 'test_support'
    assert data.build_split_manifest([game], roles, {game.black: game.started_at})['games'][0]['partition'] == 'excluded'
    assert data.build_split_manifest([game], roles, {})['games'][0]['reason'] == 'missing_time_or_cutoff'
    roles[game.white] = 'development'
    assert data.build_split_manifest([game], roles, {})['games'][0]['reason'] == 'mixed_development_test'
    roles[game.white] = 'case_study'
    assert data.build_split_manifest([game], roles, {})['games'][0]['partition'] == 'case_study'
    changed = replace(game, revision_id='other', started_at='2023-01-01T00:00:00Z')
    assert data.build_split_manifest([game, changed], roles, {})['games'][0]['reason'] == 'revision_metadata_conflict'
    roles = {game.white: 'test', game.black: 'test'}
    boundaries = {game.white: '2022-09-01T00:00:00Z', game.black: '2022-10-01T00:00:00Z'}
    assert data.build_split_manifest([game], roles, boundaries)['games'][0]['reason'] == 'ambiguous_or_equal_cutoff'


def test_split_certifies_whole_game_against_utc_cutoff():
    game, _ = normalized('1. e4 1-0')
    roles = {game.white: 'development'}
    cutoff = {game.white: '2022-09-02T02:00:00+02:00'}
    def split(start, end):
        revision = replace(game, started_at=start, ended_at=end)
        return data.build_split_manifest([revision], roles, cutoff)['games'][0]
    assert split('2022-09-01T23:00:00Z', '2022-09-01T23:59:59Z')['partition'] == 'development_support'
    assert split('2022-09-01T23:00:00Z', '2022-09-02T00:00:01Z')['reason'] == 'ambiguous_or_equal_cutoff'
    assert split('2022-09-01T23:00:00Z', '2022-09-02T00:00:00Z')['reason'] == 'ambiguous_or_equal_cutoff'
    assert split('2022-09-02T00:00:00Z', '2022-09-02T00:01:00Z')['partition'] == 'excluded'
    assert split('2022-09-02T02:00:01+02:00', None)['partition'] == 'development_query'
    assert split('2022-09-01T23:00:00Z', None)['reason'] == 'missing_time_or_cutoff'
    assert split(None, '2022-09-01T23:59:59Z')['reason'] == 'missing_time_or_cutoff'
    assert split('2022-09-02T00:01:00Z', '2022-09-01T23:59:59Z')['reason'] == 'inconsistent_game_times'


class Response:
    status = 200
    headers = {'ETag': '"v1"', 'Last-Modified': 'Thu, 01 Sep 2022 00:00:00 GMT'}
    def __enter__(self): return self
    def __exit__(self, *args): pass
    def read(self): return b'{"games": []}'


def test_collector_retry_conditional_and_failed_month(monkeypatch, tmp_path):
    requests = []
    def fetch(request, timeout):
        requests.append((request, timeout))
        if len(requests) == 1:
            raise HTTPError(request.full_url, 429, 'limited', {'Retry-After': '0'}, io.BytesIO())
        if request.full_url.endswith('2022/10'):
            raise HTTPError(request.full_url, 404, 'missing', {}, io.BytesIO())
        return Response()
    monkeypatch.setattr(data, 'urlopen', fetch)
    monkeypatch.setattr(data.time, 'sleep', lambda _: None)
    result = data.collect_archives('alice', ['2022/09', '2022/10'], tmp_path, 'pilot contact@example.org')
    first, second = result['archives']
    assert first['status'] == 'ok' and first['attempts'] == 2 and first['errors'] == ['HTTP 429']
    assert second['status'] == 'failed' and second['http_status'] == 404
    assert json.loads((tmp_path / 'manifest.json').read_text()) == result
    def unchanged(request, timeout):
        assert request.get_header('If-none-match') == '"v1"'
        raise HTTPError(request.full_url, 304, 'unchanged', {}, io.BytesIO())
    monkeypatch.setattr(data, 'urlopen', unchanged)
    assert data.collect_archives('alice', ['2022/09'], tmp_path, 'pilot')['archives'][0]['status'] == 'not_modified'
    (tmp_path / 'alice/2022/09.json').write_text('invalid')
    def invalid_304(request, timeout):
        assert request.get_header('If-none-match') is None
        raise HTTPError(request.full_url, 304, 'unchanged', {}, io.BytesIO())
    monkeypatch.setattr(data, 'urlopen', invalid_304)
    failed = data.collect_archives('alice', ['2022/09'], tmp_path, 'pilot')['archives'][0]
    assert failed['status'] == 'failed' and 'valid cache' in failed['error']


@pytest.mark.parametrize('header', ['120', 'Wed, 01 Jan 2098 00:00:00 GMT'])
def test_collector_defers_server_delays_over_local_cap(monkeypatch, tmp_path, header):
    requests, sleeps = [], []
    def limited(request, timeout):
        requests.append(request)
        raise HTTPError(request.full_url, 429, 'limited', {'Retry-After': header}, io.BytesIO())
    monkeypatch.setattr(data, 'urlopen', limited)
    monkeypatch.setattr(data.time, 'sleep', sleeps.append)
    entry = data.collect_archives('alice', ['2022/09'], tmp_path, 'pilot')['archives'][0]
    assert len(requests) == 1 and not sleeps
    assert entry['status'] == 'failed' and entry['retry_after_seconds'] > 30
    assert 'deferred' in entry['error']
    if header == '120':
        assert entry['retry_after_seconds'] == 120


@pytest.mark.parametrize('header', ['NaN', 'inf', '-1'])
def test_collector_invalid_retry_after_uses_finite_backoff(monkeypatch, tmp_path, header):
    requests, sleeps = [], []
    def fetch(request, timeout):
        requests.append(request)
        if len(requests) == 1:
            raise HTTPError(request.full_url, 429, 'limited', {'Retry-After': header}, io.BytesIO())
        return Response()
    monkeypatch.setattr(data, 'urlopen', fetch)
    monkeypatch.setattr(data.time, 'sleep', sleeps.append)
    entry = data.collect_archives('alice', ['2022/09'], tmp_path, 'pilot')['archives'][0]
    assert entry['status'] == 'ok' and sleeps == [1]


@pytest.mark.parametrize('username,months', [('../x', ['2022/09']), ('x', ['2022/13']), ('x', ['2022/09/..']), ('x', ['2022/09', '2022/09'])])
def test_scope_rejects_traversal_and_duplicates(tmp_path, username, months):
    with pytest.raises(ValueError):
        data.collect_archives(username, months, tmp_path, 'pilot')
