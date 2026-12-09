import pytest

from experiments.player_analysis.learning_contract import FEATURE_NAMES
from experiments.player_analysis.study_evaluation import (
    apply_calibration, calibrate_intercept, evaluate_future_patterns,
    evaluate_predictions, paired_compare,
)


def row(identifier, actor='a', partition='development_query', label=0, date='2026-11-02', **features):
    values = dict.fromkeys(FEATURE_NAMES, 0.0)
    values.update(features)
    return {'row_id': identifier, 'revision_id': identifier, 'source_game_id': identifier,
            'actor': actor, 'partition': partition, 'features': values, 'label': label,
            'selection_probability': 1, 'before_fen': 'fen', 'actual_uci': 'a2a3',
            'started_at': date, 'time_class': 'blitz', 'rating_band': '1000-1600'}


def test_user_macro_missing_classes_and_unknown_coverage():
    rows = [row('a1'), row('a2'), row('b1', actor='b', label=1)]
    report = evaluate_predictions(rows, [.1, .1, .5], bootstrap_replicates=10)
    assert report['macro']['brier'] == pytest.approx((.01 + .25) / 2)
    assert report['macro']['pr_auc'] is None
    assert report['macro']['pr_auc_users'] == 0
    assert report['small_sample']
    assert report['subgroups']['history']['unknown']['users'] == 2
    assert report['subgroups']['increment']['unknown']['rows'] == 3


def test_paired_delta_is_user_macro_and_positive_is_worse():
    rows = [row('a1'), row('a2'), row('b1', actor='b')]
    result = paired_compare(rows, [0, 0, 0], [.2, .2, .6], replicates=20)
    assert result['brier_delta'] == pytest.approx(.2)
    assert result['direction'] == 'positive_is_worse'
    assert result['ci95'] is not None


def test_reject_duplicates_game_leak_and_sealed_test():
    a = row('a')
    with pytest.raises(ValueError):
        evaluate_predictions([a, a], [.2, .2])
    b = row('b', partition='development_support')
    b['source_game_id'] = a['source_game_id']
    with pytest.raises(ValueError):
        evaluate_predictions([a, b], [.2, .2])
    with pytest.raises(ValueError):
        evaluate_predictions([row('t', partition='test_query')], [.2])


def test_future_ranking_and_direction_are_selected_only_from_support():
    support = [row('s1', partition='development_support', label=1, date='2026-10-01', time_pressure=1),
               row('s2', partition='development_support', label=0, date='2026-10-02', iqp_actor=1)]
    query = [row('q1', label=0, time_pressure=1), row('q2', label=1, iqp_actor=1)]
    result = evaluate_future_patterns(support, query, [.1, .8], [.9, .1])
    claims = result['claims']
    assert [c['situation'] for c in claims] == ['time_pressure', 'iqp_actor']
    assert claims[0]['support_direction'] == 'positive'
    assert claims[0]['query_residual_effect'] == pytest.approx(-.9)
    assert claims[0]['direction_reproduced'] is False
    assert result['expert_precision'] is None
    with pytest.raises(ValueError):
        evaluate_future_patterns(support, [dict(query[0], source_game_id='s1')], [.1, .8], [.9])


def test_calibration_requires_disjoint_calibration_and_both_classes():
    rows = [row('c1', partition='calibration_query'), row('c2', partition='calibration_query', label=1)]
    artifact = calibrate_intercept(rows, [.2, .2])
    assert apply_calibration([.2], artifact) == pytest.approx([.5])
    with pytest.raises(ValueError):
        calibrate_intercept(rows[:1], [.2])
    with pytest.raises(ValueError):
        calibrate_intercept([row('d')], [.2])
