"""Evidence-preserving dataset, expert and adoption audits."""
from __future__ import annotations

import json
import math
from collections import defaultdict
from pathlib import Path

from .learning_contract import FEATURE_NAMES


def _role(partition):
    return partition.split('_', 1)[0]


def _participants(row):
    values = [row.get('actor'), *row.get('participant_actors', []),
              *row.get('participant_roles', {}).keys()]
    return {value.casefold() for value in values if isinstance(value, str) and value}


def audit_dataset(rows):
    games, actors, ids = defaultdict(set), defaultdict(set), set()
    issues, train_positions, development_positions = [], set(), set()
    temporal = defaultdict(lambda: defaultdict(list))
    participants_known = True
    for row in rows:
        rid = row.get('row_id')
        if rid is None or rid in ids:
            issues.append({'type': 'duplicate_or_missing_row_id', 'row_id': rid})
        ids.add(rid)
        partition = row.get('partition')
        game = row.get('source_game_id')
        actor = row.get('actor')
        if not partition or not game or not actor:
            issues.append({'type': 'missing_identity', 'row_id': rid})
            continue
        role = _role(partition)
        games[game].add(partition)
        actors[actor.casefold()].add(role)
        participant_actors = row.get('participant_actors')
        participant_roles = row.get('participant_roles')
        if not isinstance(participant_actors, list) or len(participant_actors) != 2 or not isinstance(participant_roles, dict):
            participants_known = False
        if role == 'train' and ('any_hogs' in _participants(row) or any(
                value in ('calibration', 'development', 'test', 'reserved')
                for value in (participant_roles or {}).values())):
            issues.append({'type': 'reserved_user_in_train', 'row_id': rid, 'game': game})
        features = row.get('features')
        if not isinstance(features, dict) or set(features) != set(FEATURE_NAMES) or any(
                not isinstance(v, (int, float)) or not math.isfinite(v) for v in features.values()):
            issues.append({'type': 'feature_schema_or_future_feature', 'row_id': rid})
        if partition.endswith(('_support', '_query')):
            kind = partition.rsplit('_', 1)[-1]
            temporal[(role, actor.casefold())][kind].append(
                (row.get('ended_at') or row.get('started_at')) if kind == 'support' else row.get('started_at'))
        position = row.get('before_fen')
        if position:
            # The first four FEN fields define a chess position including side and rights.
            key = ' '.join(position.split()[:4])
            if role == 'train':
                train_positions.add(key)
            elif role == 'development':
                development_positions.add(key)
    for game, partitions in games.items():
        if len(partitions) > 1:
            issues.append({'type': 'game_cross_partition', 'game': game, 'partitions': sorted(partitions)})
    for actor, roles in actors.items():
        if len(roles) > 1:
            issues.append({'type': 'actor_role_overlap', 'actor': actor, 'roles': sorted(roles)})
    for (role, actor), partitions in temporal.items():
        support, query = partitions['support'], partitions['query']
        if support and query and (not all(support) or not all(query) or max(support) >= min(query)):
            issues.append({'type': 'temporal_split', 'role': role, 'actor': actor})
    shared = sorted(train_positions & development_positions)
    if not participants_known and rows:
        issues.append({'type': 'participant_metadata_incomplete'})
    return {'status': 'passed' if rows and not issues else 'blocked', 'rows': len(rows),
            'issues': issues, 'participant_metadata_complete': participants_known and bool(rows),
            'shared_train_development_positions': {'count': len(shared), 'keys': shared,
                'strict_development_exclusion_keys': shared,
                'interpretation': 'Exclude these position keys for a separate strict evaluation; no position-disjoint generalization is established.'}}


def validate_expert_annotations(path, expected_evidence, rubric):
    blocked = {'status': 'blocked', 'expert_precision': None,
               'reason': 'Independent locked human annotations are required'}
    if not path or not Path(path).is_file():
        return blocked
    try:
        with Path(path).open() as stream:
            document = json.load(stream)
    except (ValueError, OSError) as exc:
        return {**blocked, 'reason': f'Cannot read annotations: {exc}'}
    if not isinstance(document, dict) or document.get('rubric_version') != rubric.get('version'):
        return {**blocked, 'reason': 'Missing or mismatched rubric version'}
    raters = document.get('raters', [])
    if not isinstance(raters, list) or len(raters) < 2 or any(
            not isinstance(r, dict) or not r.get('id') or r.get('type') != 'human' or
            r.get('independent') is not True or r.get('labels_locked') is not True for r in raters):
        return {**blocked, 'reason': 'Two identified independent human raters with locked original labels required'}
    rater_ids = [r['id'] for r in raters]
    if len(set(rater_ids)) != len(rater_ids):
        return {**blocked, 'reason': 'Rater identities must be distinct'}
    annotations = document.get('annotations', [])
    if not isinstance(annotations, list):
        return {**blocked, 'reason': 'Annotations must be a list'}
    expected = set(expected_evidence)
    if not expected:
        return {**blocked, 'reason': 'Expected evidence manifest is empty'}
    originals = defaultdict(dict)
    adjudications = {}
    for annotation in annotations:
        if not isinstance(annotation, dict):
            return {**blocked, 'reason': 'Invalid annotation'}
        evidence = annotation.get('evidence_id')
        rater = annotation.get('rater_id')
        label = annotation.get('label')
        if evidence not in expected or rater not in rater_ids or label not in ('true', 'false', 'unknown') or annotation.get('locked') is not True:
            return {**blocked, 'reason': 'Unexpected evidence, rater, label or unlocked original'}
        if rater in originals[evidence]:
            return {**blocked, 'reason': 'Duplicate original label'}
        originals[evidence][rater] = label
    for item in document.get('adjudications', []):
        if not isinstance(item, dict) or item.get('evidence_id') not in expected or item.get('reviewer_id') in rater_ids or not item.get('reviewer_id') or item.get('label') not in ('true', 'false', 'unknown'):
            return {**blocked, 'reason': 'Invalid independent adjudication'}
        adjudications[item['evidence_id']] = item['label']
    for evidence in expected:
        labels = originals[evidence]
        if len(labels) < 2:
            return {**blocked, 'reason': 'Missing independent original labels', 'evidence_id': evidence}
        if len(set(labels.values())) > 1 and evidence not in adjudications:
            return {**blocked, 'reason': 'Disagreement requires independent adjudication', 'evidence_id': evidence}
    return {'status': 'passed', 'expert_precision': None, 'reason': 'Annotations validated; claim-level precision must be separately computed',
            'evidence_count': len(expected), 'rater_ids': rater_ids, 'original_labels_retained': True}


def build_gate_report(config, dataset_audit, results, expert_audit, capabilities):
    evaluation = config.get('evaluation', {})
    required = ('minimum_coverage', 'minimum_effect', 'minimum_improvement', 'subgroup_tolerance')
    missing = [key for key in required if evaluation.get(key) is None]
    unsupported = [name for name in ('greek_gift', 'sacrifice_compensation')
                   if capabilities.get(name, {}).get('support') != 'supported']
    blockers = []
    if dataset_audit.get('status') != 'passed':
        blockers.append('dataset_audit')
    if expert_audit.get('status') != 'passed':
        blockers.append('independent_experts')
    if missing:
        blockers.append('unfixed_final_test_criteria')
    if unsupported:
        blockers.append('required_tactical_coverage')
    # Opening test additionally requires explicit preregistration and disjoint evidence.
    if evaluation.get('final_test_access') != 'authorized_after_preregistration':
        blockers.append('final_test_sealed')
    if not results.get('preregistered_candidate_and_criteria'):
        blockers.append('candidate_and_criteria_not_preregistered')
    if results.get('pretest_gates_passed') is not True:
        blockers.append('pretest_quality_and_coverage_not_passed')
    test_open = not blockers
    runs = [value for value in results.values() if isinstance(value, dict) and value.get('candidate')]
    def candidate_runs(names):
        return [run for run in runs if str(run['candidate']).split('_', 1)[0] in names]
    def mean_brier(name):
        seeds = config.get('seeds', [])
        if not seeds or len(set(seeds)) != len(seeds):
            return None
        by_seed = defaultdict(list)
        for run in candidate_runs({name}):
            if run.get('seed') in seeds:
                by_seed[run['seed']].append(run)
        values = []
        for seed in seeds:
            matching = by_seed[seed]
            if len(matching) != 1 or matching[0].get('status') != 'ok':
                return None
            value = ((matching[0].get('metrics') or {}).get('macro') or {}).get('brier')
            if not isinstance(value, (int, float)) or not math.isfinite(value):
                return None
            values.append(value)
        return sum(values) / len(values)
    b1, b4 = mean_brier('B1'), mean_brier('B4')
    improvement = b1 - b4 if b1 is not None and b4 is not None else None
    adaptation_indicated = improvement is not None and improvement >= .005
    adaptation_runs = candidate_runs({'B5', 'B6'})
    phases = {
        'P0': {'status': 'passed' if config and evaluation else 'blocked', 'evidence': 'configuration and evaluation contract'},
        'P1': {'status': 'experimental' if results.get('pilot') else 'blocked', 'evidence': results.get('pilot')},
        'P2': {'status': 'experimental' if candidate_runs({'B0', 'B1', 'B2'}) else 'blocked',
               'evidence': candidate_runs({'B0', 'B1', 'B2'})},
        'P3': {'status': 'experimental' if candidate_runs({'B3', 'B4'}) else 'blocked',
               'evidence': candidate_runs({'B3', 'B4'}), 'coverage_blockers': unsupported},
        'P4': {'status': 'experimental' if adaptation_runs else 'blocked' if improvement is None else 'not_indicated',
               'evidence': adaptation_runs, 'b1_mean_development_brier': b1,
               'b4_mean_development_brier': b4, 'b4_brier_improvement': improvement,
               'b5_b6_indicated': adaptation_indicated,
               'b5_b6_decision': 'indicated_for_feasibility_only' if adaptation_indicated else
                                 'not_indicated' if improvement is not None else 'deferred_missing_comparison',
               'e2_e3_decision': 'deferred_not_rejected_unresolved_tactical_labels_and_need',
               'conditional_rule': 'B5/B6 feasibility only if all configured seeds succeed for both B1 and B4 and mean development B4 Brier improves on B1 by at least 0.005; production adoption additionally requires future diagnostic benefit and cost gates. E2/E3 are deferred, not rejected, while tactical labels, expert validation or evaluation-speed need remain unresolved.'},
        'P5': {'status': 'blocked', 'evidence': 'Final test and production latency acceptance not established', 'blockers': blockers or ['final_test_not_evaluated']},
        'P6': {'status': 'experimental' if results.get('artifact_export') else 'blocked',
               'evidence': results.get('artifact_export'), 'artifact_status': 'research_only_not_adopted'},
    }
    return {'phases': phases, 'test_open': test_open, 'production_adoption': 'blocked',
            'blockers': blockers, 'missing_final_criteria': missing,
            'required_tactical_coverage_blockers': unsupported,
            'expert_precision': expert_audit.get('expert_precision'),
            'artifact_status': 'research_only_not_adopted'}
