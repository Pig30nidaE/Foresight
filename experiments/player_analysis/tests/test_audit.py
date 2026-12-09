from experiments.player_analysis.audit import audit_dataset, build_gate_report, validate_expert_annotations
from experiments.player_analysis.learning_contract import FEATURE_NAMES


def row(identifier, actor='a', partition='development_support', date='2026-10-01'):
    return {'row_id': identifier, 'source_game_id': identifier, 'actor': actor,
            'participant_actors': [actor, 'other'], 'participant_roles': {actor: partition.split('_')[0]},
            'partition': partition, 'started_at': date, 'before_fen': '8/8/8/8/8/8/8/8 w - - 0 1',
            'features': dict.fromkeys(FEATURE_NAMES, 0.0)}


def test_temporal_game_and_role_leakage():
    first = row('s', date='2026-11-03')
    second = row('q', partition='development_query', date='2026-11-02')
    second['source_game_id'] = 's'
    third = row('t', partition='train')
    report = audit_dataset([first, second, third])
    types = {issue['type'] for issue in report['issues']}
    assert {'temporal_split', 'game_cross_partition', 'actor_role_overlap'} <= types
    assert report['shared_train_development_positions']['count'] == 1
    assert report['status'] == 'blocked'


def test_reserved_opponent_and_future_feature_block():
    training = row('t', partition='train')
    training['participant_roles']['opponent-pseudonym'] = 'test'
    training['features']['post_move_clock'] = 1
    types = {issue['type'] for issue in audit_dataset([training])['issues']}
    assert 'reserved_user_in_train' in types
    assert 'feature_schema_or_future_feature' in types


def test_missing_experts_and_unfixed_gate_block_test(tmp_path):
    expert = validate_expert_annotations(tmp_path / 'missing.json', ['evidence'], {'version': 'v1'})
    report = build_gate_report({'evaluation': {'final_test_access': 'sealed'}},
                               {'status': 'passed'}, {}, expert, {})
    assert expert['expert_precision'] is None
    assert not report['test_open']
    assert report['phases']['P5']['status'] == 'blocked'
    assert 'required_tactical_coverage' in report['blockers']
    assert report['artifact_status'] == 'research_only_not_adopted'


def test_self_generated_raters_cannot_pass(tmp_path):
    path = tmp_path / 'annotations.json'
    path.write_text('{"rubric_version":"v1","raters":[{"id":"model", "type":"model", "independent":true, "labels_locked":true}]}')
    assert validate_expert_annotations(path, ['x'], {'version': 'v1'})['status'] == 'blocked'


def test_adaptation_branch_is_only_development_feasibility():
    config = {'seeds': [1, 2], 'evaluation': {'final_test_access': 'sealed'}}
    results = {
        'b1-1': {'candidate': 'B1', 'seed': 1, 'status': 'ok', 'metrics': {'macro': {'brier': .20}}},
        'b1-2': {'candidate': 'B1', 'seed': 2, 'status': 'ok', 'metrics': {'macro': {'brier': .20}}},
        'b4-1': {'candidate': 'B4', 'seed': 1, 'status': 'ok', 'metrics': {'macro': {'brier': .19}}},
        'b4-2': {'candidate': 'B4', 'seed': 2, 'status': 'ok', 'metrics': {'macro': {'brier': .19}}},
    }
    report = build_gate_report(config, {'status': 'passed'}, results,
                               {'status': 'blocked'}, {})
    assert report['phases']['P4']['b5_b6_indicated'] is True
    assert report['phases']['P4']['e2_e3_decision'].startswith('deferred')
    assert report['production_adoption'] == 'blocked'
    assert report['test_open'] is False


def test_adaptation_branch_defers_if_seed_missing_or_failed():
    config = {'seeds': [1, 2], 'evaluation': {'final_test_access': 'sealed'}}
    results = {
        'b1-1': {'candidate': 'B1', 'seed': 1, 'status': 'ok', 'metrics': {'macro': {'brier': .3}}},
        'b1-2': {'candidate': 'B1', 'seed': 2, 'status': 'ok', 'metrics': {'macro': {'brier': .3}}},
        'b4-1': {'candidate': 'B4', 'seed': 1, 'status': 'ok', 'metrics': {'macro': {'brier': .1}}},
    }
    for failed in (False, True):
        if failed:
            results['b4-2'] = {'candidate': 'B4', 'seed': 2, 'status': 'failed'}
        report = build_gate_report(config, {'status': 'passed'}, results, {'status': 'blocked'}, {})
        assert report['phases']['P4']['b5_b6_indicated'] is False
        assert report['phases']['P4']['b5_b6_decision'] == 'deferred_missing_comparison'
        assert report['test_open'] is False
