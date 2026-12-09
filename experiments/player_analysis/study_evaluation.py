"""Independent, user-macro evaluation on sealed development data."""
from __future__ import annotations

import math
import random
from collections import defaultdict

from .learning_contract import SITUATION_NAMES, validate_rows
from .metrics import binary_metrics


def _validate(rows, probabilities, gate_token=None):
    validate_rows(rows, allow_test=bool(gate_token and gate_token.get('test_open') is True))
    if len(rows) != len(probabilities):
        raise ValueError('Predictions must match rows')
    binary_metrics([r['label'] for r in rows], probabilities)
    games = {}
    actors = {}
    for row in rows:
        game = row['source_game_id']
        partition = row['partition']
        role = partition.split('_', 1)[0]
        if game in games and games[game] != partition:
            raise ValueError('Game crosses partitions')
        games[game] = partition
        actor = row['actor'].casefold()
        if actor in actors and actors[actor] != role:
            raise ValueError('Actor crosses roles')
        actors[actor] = role
        if role == 'train' and any(value in ('calibration', 'development', 'test', 'reserved')
                                   for value in row.get('participant_roles', {}).values()):
            raise ValueError('Reserved participant in training game')


def _groups(rows):
    users = defaultdict(list)
    for i, row in enumerate(rows):
        users[row['actor']].append(i)
    return users


def _macro(rows, probabilities, indices):
    users = defaultdict(list)
    for i in indices:
        users[rows[i]['actor']].append(i)
    per_user = {}
    for actor, ids in users.items():
        per_user[actor] = binary_metrics([rows[i]['label'] for i in ids],
                                         [probabilities[i] for i in ids],
                                         [1 / rows[i]['selection_probability'] for i in ids])
    summary = {}
    for name in ('brier', 'log_loss', 'pr_auc'):
        values = [metrics[name] for metrics in per_user.values() if metrics[name] is not None]
        summary[name] = sum(values) / len(values) if values else None
        summary[name + '_users'] = len(values)
    return summary, per_user


def _cluster_samples(rows, replicates, seed):
    if replicates < 0:
        raise ValueError('replicates must be nonnegative')
    users = _groups(rows)
    clustered = {}
    for actor, indices in users.items():
        games = defaultdict(list)
        for i in indices:
            games[rows[i]['source_game_id']].append(i)
        clustered[actor] = list(games.values())
    rng = random.Random(seed)
    actors = list(clustered)
    for _ in range(replicates):
        sample = []
        for actor in rng.choices(actors, k=len(actors)) if actors else []:
            games = clustered[actor]
            sample.append([i for game in rng.choices(games, k=len(games)) for i in game])
        yield sample


def _interval(values):
    values = sorted(v for v in values if v is not None and math.isfinite(v))
    if len(values) < 2:
        return None
    def quantile(q):
        pos = (len(values) - 1) * q
        lo = int(pos)
        return values[lo] + (values[min(lo + 1, len(values) - 1)] - values[lo]) * (pos - lo)
    return [quantile(.025), quantile(.975)]


def _bootstrap_macro(rows, probabilities, replicates, seed):
    samples = defaultdict(list)
    for clusters in _cluster_samples(rows, replicates, seed):
        metrics = [binary_metrics([rows[i]['label'] for i in ids], [probabilities[i] for i in ids],
                                  [1 / rows[i]['selection_probability'] for i in ids])
                   for ids in clusters]
        for name in ('brier', 'log_loss', 'pr_auc'):
            values = [m[name] for m in metrics if m[name] is not None]
            samples[name].append(sum(values) / len(values) if values else None)
    return {name: {'ci95': _interval(samples[name]),
                   'valid_replicates': sum(v is not None for v in samples[name])}
            for name in ('brier', 'log_loss', 'pr_auc')}


def _subgroup(row, name):
    if name == 'time_class':
        return row.get('time_class') or 'unknown'
    if name == 'rating_band':
        return row.get('rating_band') if row.get('rating_band') is not None else 'unknown'
    if name == 'increment':
        increment = row.get('increment_seconds')
        if increment is None:
            return 'unknown'
        return 'with_increment' if increment > 0 else 'without_increment'
    history = row.get('history_games')
    return str(history) if history is not None else 'unknown'


def evaluate_predictions(rows, probabilities, seed=0, bootstrap_replicates=200, *, gate_token=None):
    _validate(rows, probabilities, gate_token)
    macro, per_user = _macro(rows, probabilities, range(len(rows)))
    coverage = {}
    for name in ('time_class', 'rating_band', 'increment', 'history'):
        groups = defaultdict(list)
        for i, row in enumerate(rows):
            groups[str(_subgroup(row, name))].append(i)
        coverage[name] = {}
        for value, indices in sorted(groups.items()):
            scores, users = _macro(rows, probabilities, indices)
            coverage[name][value] = {'rows': len(indices), 'users': len(users),
                                     'games': len({rows[i]['source_game_id'] for i in indices}),
                                     'small_sample': len(users) < 20, 'macro': scores}
    return {'rows': len(rows), 'users': len(per_user),
            'games': len({r['source_game_id'] for r in rows}),
            'small_sample': len(per_user) < 20, 'macro': macro, 'per_user': per_user,
            'subgroups': coverage,
            'uncertainty': {'method': 'hierarchical_user_then_game_bootstrap',
                            'replicates': bootstrap_replicates,
                            'metrics': _bootstrap_macro(rows, probabilities, bootstrap_replicates, seed)}}


def paired_compare(rows, baseline, candidate, seed=0, replicates=200, *, gate_token=None):
    _validate(rows, baseline, gate_token)
    _validate(rows, candidate, gate_token)
    def delta(indices):
        weights = [1 / rows[i]['selection_probability'] for i in indices]
        return sum(w * ((candidate[i] - rows[i]['label']) ** 2 - (baseline[i] - rows[i]['label']) ** 2)
                   for i, w in zip(indices, weights)) / sum(weights)
    per_user = {actor: delta(ids) for actor, ids in _groups(rows).items()}
    samples = [sum(delta(ids) for ids in clusters) / len(clusters) if clusters else None
               for clusters in _cluster_samples(rows, replicates, seed)]
    return {'brier_delta': sum(per_user.values()) / len(per_user) if per_user else None,
            'direction': 'positive_is_worse', 'per_user': per_user, 'users': len(per_user),
            'small_sample': len(per_user) < 20, 'ci95': _interval(samples),
            'bootstrap': 'hierarchical_user_then_game', 'replicates': replicates}


def evaluate_future_patterns(support_rows, query_rows, support_probabilities, query_probabilities, *, gate_token=None):
    _validate(support_rows, support_probabilities, gate_token)
    _validate(query_rows, query_probabilities, gate_token)
    if {r['row_id'] for r in support_rows} & {r['row_id'] for r in query_rows}:
        raise ValueError('Duplicate row across support and query')
    if {r['source_game_id'] for r in support_rows} & {r['source_game_id'] for r in query_rows}:
        raise ValueError('Game crosses support and query')
    if any(not r['partition'].endswith('_support') for r in support_rows) or any(
            not r['partition'].endswith('_query') for r in query_rows):
        raise ValueError('Expected support and query partitions')
    support_actors = {r['actor'] for r in support_rows}
    if not {r['actor'] for r in query_rows} <= support_actors:
        raise ValueError('Query actor missing from support')
    for actor in support_actors:
        support = [r.get('ended_at') or r['started_at'] for r in support_rows if r['actor'] == actor]
        query = [r['started_at'] for r in query_rows if r['actor'] == actor]
        support_roles = {r['partition'].split('_', 1)[0] for r in support_rows if r['actor'] == actor}
        query_roles = {r['partition'].split('_', 1)[0] for r in query_rows if r['actor'] == actor}
        if query and (support_roles != query_roles or not all(support) or not all(query) or max(support) >= min(query)):
            raise ValueError('Support must strictly precede query in the same role')
    def residual(rows, probs, indices):
        weights = [1 / rows[i]['selection_probability'] for i in indices]
        return sum(w * (rows[i]['label'] - probs[i]) for i, w in zip(indices, weights)) / sum(weights)
    claims = []
    for actor in sorted(support_actors):
        selected = []
        for situation in SITUATION_NAMES:
            ids = [i for i, r in enumerate(support_rows) if r['actor'] == actor and r['features'][situation] == 1
                   and not (situation == 'time_pressure' and r['features']['time_pressure_unknown'])]
            if ids:
                effect = residual(support_rows, support_probabilities, ids)
                selected.append((situation, effect, len(ids)))
        selected.sort(key=lambda item: (-abs(item[1]), item[0]))
        for rank, (situation, effect, count) in enumerate(selected, 1):
            ids = [i for i, r in enumerate(query_rows) if r['actor'] == actor and r['features'][situation] == 1
                   and not (situation == 'time_pressure' and r['features']['time_pressure_unknown'])]
            future = residual(query_rows, query_probabilities, ids) if ids else None
            claims.append({'actor': actor, 'situation': situation, 'support_rank': rank,
                           'support_effect': effect, 'support_direction': 'positive' if effect > 0 else 'negative' if effect < 0 else 'zero',
                           'support_observed_opportunities': count, 'support_engine_valid_labels': count,
                           'query_observed_opportunities': len(ids), 'query_engine_valid_labels': len(ids),
                           'query_residual_effect': future,
                           'direction_reproduced': (future * effect > 0) if future is not None and effect != 0 else None,
                           'small_sample': count < 20 or len(ids) < 20})
    return {'selection': 'support_only', 'claims': claims, 'expert_precision': None,
            'opportunity_scope': 'Observed engine-valid sampled learning rows only; unlabelled opportunities are not measured here.',
            'expert_precision_reason': 'independent_annotations_required'}


def calibrate_intercept(calibration_rows, probs):
    _validate(calibration_rows, probs)
    if not calibration_rows or any(r['partition'] != 'calibration_query' for r in calibration_rows):
        raise ValueError('Calibration requires nonempty calibration_query only')
    labels = [r['label'] for r in calibration_rows]
    if len(set(labels)) != 2:
        raise ValueError('Calibration requires both outcome classes')
    if any(p <= 0 or p >= 1 for p in probs):
        raise ValueError('Intercept calibration requires probabilities strictly between zero and one')
    from scipy.optimize import brentq
    logits = [math.log(p / (1 - p)) for p in probs]
    def sigmoid(x):
        return 1 / (1 + math.exp(-x)) if x >= 0 else math.exp(x) / (1 + math.exp(x))
    def derivative(intercept):
        return sum((sigmoid(x + intercept) - y) / row['selection_probability']
                   for x, y, row in zip(logits, labels, calibration_rows))
    offset = brentq(derivative, -1000, 1000)
    return {'method': 'intercept', 'intercept': offset, 'partition': 'calibration_query',
            'row_ids': [r['row_id'] for r in calibration_rows],
            'actors': sorted({r['actor'] for r in calibration_rows}),
            'games': sorted({r['source_game_id'] for r in calibration_rows})}


def apply_calibration(probs, artifact):
    offset = artifact['intercept']
    if artifact.get('method') != 'intercept' or not math.isfinite(offset):
        raise ValueError('Invalid calibration artifact')
    result = []
    for p in probs:
        if not math.isfinite(p) or not 0 <= p <= 1:
            raise ValueError('Invalid probability')
        if p in (0, 1):
            result.append(float(p))
            continue
        x = math.log(p / (1 - p)) + offset
        result.append(1 / (1 + math.exp(-x)) if x >= 0 else math.exp(x) / (1 + math.exp(x)))
    return result
