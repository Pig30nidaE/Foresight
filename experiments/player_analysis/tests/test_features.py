from dataclasses import replace

from experiments.player_analysis.data import normalize_game
from experiments.player_analysis.features import predecision_features
from experiments.player_analysis.learning_contract import FEATURE_NAMES


def test_features_ignore_future_information_and_played_move():
    raw = {"url": "https://www.chess.com/game/live/10", "rules": "chess", "white": {"username": "a", "rating": 1100}, "black": {"username": "b", "rating": 1200}, "time_control": "60+2", "pgn": '[Result "1-0"]\n\n1. e4 e5 1-0'}
    game, decisions = normalize_game(raw, "chess.com:fixture", "salt")
    decision = decisions[0]
    actual = predecision_features(game, decision)
    altered = predecision_features(replace(game, result="0-1", termination="other", moves=("d2d4",)), replace(decision, actual_uci="d2d4", clock_after=0, elapsed_seconds=999, clock_status="inconsistent"))
    assert actual == altered
    assert set(actual) == set(FEATURE_NAMES)
    assert actual["clock_fraction"] == 1
    assert actual["material_balance"] == 0


def test_unknown_clock_and_missing_ratings_are_explicit():
    raw = {"url": "https://www.chess.com/game/live/11", "rules": "chess", "white": {"username": "a"}, "black": {"username": "b"}, "time_control": "40/7200:3600", "pgn": '[Result "1-0"]\n\n1. e4 1-0'}
    game, decisions = normalize_game(raw, "chess.com:fixture", "salt")
    features = predecision_features(game, decisions[0])
    assert features["clock_missing"] == features["time_pressure_unknown"] == 1
    assert features["actor_rating_missing"] == features["opponent_rating_missing"] == 1
    assert features["time_pressure"] == features["clock_fraction"] == 0
