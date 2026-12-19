from app.features.dashboard.services.tactical_analysis import TacticalAnalysisService
from app.models.schemas import GameSummary, GameResult, Platform


MY_IQP_PGN = (
    "1. d4 d5 2. c4 e6 3. cxd5 exd5 4. Nc3 Nf6 5. Bg5 Be7 6. e3 O-O "
    "7. Bd3 c6 8. Qc2 Nbd7 9. Nge2 Re8 10. O-O Nf8 11. f3 Nh5 12. Bxe7 Qxe7 "
    "13. e4 dxe4 14. Nxe4 Be6 15. Rae1 Rad8 16. N4g3 Nf6 17. b3 Qd6 "
    "18. Qc3 Nd5 19. Qd2 Nb4 20. Bb1"
)

NO_IQP_PGN = (
    "1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7 6. Re1 b5 "
    "7. Bb3 d6 8. c3 O-O 9. h3 Nb8 10. d4 Nbd7 11. c4 b4 12. a3 c5 "
    "13. d5 a5 14. Nbd2 Ne8 15. Nf1 g6 16. Bh6 Ng7 17. axb4 cxb4 "
    "18. Ba4 Nc5 19. Bc6 Ra6 20. Bb5"
)


def _mk_game(game_id: str, result: GameResult, pgn: str) -> GameSummary:
    return GameSummary(
        game_id=game_id,
        platform=Platform.chessdotcom,
        white="tester",
        black="opponent",
        result=result,
        time_class="blitz",
        pgn=pgn,
        url=f"https://www.chess.com/game/live/{game_id}",
    )


def test_iqp_pattern_provides_comparison_chart_data():
    svc = TacticalAnalysisService()

    games = [
        _mk_game("iqp1", GameResult.win, MY_IQP_PGN),
        _mk_game("iqp2", GameResult.win, MY_IQP_PGN),
        _mk_game("iqp3", GameResult.draw, MY_IQP_PGN),
        _mk_game("iqp4", GameResult.loss, MY_IQP_PGN),
        _mk_game("iqp5", GameResult.win, MY_IQP_PGN),
        _mk_game("none1", GameResult.win, NO_IQP_PGN),
        _mk_game("none2", GameResult.loss, NO_IQP_PGN),
        _mk_game("none3", GameResult.draw, NO_IQP_PGN),
    ]

    patterns = svc.analyze(games, "tester")["patterns"]
    chart = next(p["chart_data"] for p in patterns if p["situation_id"] == 10)
    assert chart["type"] == "iqp_comparison"
    assert chart["my_iqp_count"] == 5
    assert chart["none_iqp_count"] == 3
    assert chart["my_iqp_games"] == ["iqp1", "iqp2", "iqp3", "iqp4", "iqp5"]
    assert chart["my_quality_avg"] == 0.7
    assert chart["none_quality_avg"] == 0.5
    assert chart["my_vs_none_diff"] == 0.2


def test_isolated_pawns_respect_rank_color_and_neighbors_on_any_rank():
    svc = TacticalAnalysisService()

    def isolated(position, move):
        return svc._has_iqp(f'[SetUp "1"]\n[FEN "{position} w - - 0 1"]\n\n1. {move} *')

    assert isolated("4k3/8/8/8/8/3P4/8/4K3", "d4")
    assert not isolated("4k3/8/8/8/8/3P4/2P5/4K3", "d4")
    assert not isolated("4k3/8/8/8/8/8/4P3/4K3", "e3")
    assert isolated("4k3/8/8/4p3/8/8/8/4K3", "Kd2")
    assert not isolated("4k3/5p2/8/4p3/8/8/8/4K3", "Kd2")
    assert not isolated("4k3/8/3p4/8/8/8/8/4K3", "Kd2")


def test_only_complete_mainline_positions_contribute_and_bad_games_stay_private(caplog):
    svc = TacticalAnalysisService()
    setup = '[SetUp "1"]\n[FEN "4k3/8/8/8/8/3P4/8/4K3 w - - 0 1"]\n\n'
    assert not svc._has_iqp(setup + "1. Kd2 (1. d4) *")
    assert svc._has_iqp(setup + "1. d4 Kd7 *")
    assert not svc._has_iqp(setup + "1. d4 Ke2 *")
    assert "4k3/" not in caplog.text


def test_analysis_counts_only_finished_games_and_keeps_empty_averages_finite():
    svc = TacticalAnalysisService()
    games = [_mk_game(str(i), GameResult.draw, "") for i in range(300)]
    updates = []
    result = svc.analyze(games, "tester", progress_callback=lambda p, stage, message, n, total: updates.append((p, n)))
    assert updates[0] == (35, 0) and updates[-1] == (100, 300)
    assert all(p < q and a < b for (p, a), (q, b) in zip(updates, updates[1:]))
    chart = result["patterns"][0]["chart_data"]
    assert chart["none_iqp_count"] == 300 and chart["my_quality_avg"] == 0
    assert chart["my_vs_none_diff"] == -0.5
