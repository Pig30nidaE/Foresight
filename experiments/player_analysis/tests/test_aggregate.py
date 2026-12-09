import gzip

import pytest

from experiments.player_analysis.aggregate import evaluate, index_rows


def test_duplicate_forecast_is_not_overwritten(tmp_path):
    path = tmp_path / 'forecasts.jsonl.gz'
    with gzip.open(path, 'wt') as stream:
        stream.write('{"uid":"local-a"}\n{"uid":"local-a"}\n')
    with pytest.raises(ValueError, match='duplicate player'):
        index_rows(path)


def test_unavailable_window_cannot_be_replaced_by_a_negative_or_dropped_player():
    roster = {'a': {'band': '<1500'}}
    protocol = {'model': {'seed': 1}, 'label_policy': {'topics': ['in_check']}, 'minimum_scored_per_rating_band': 10}
    forecasts = {'a': {'probabilities': {'in_check': {'personal_no_rating': .4, 'incumbent': .3, 'population': .5}}, 'proposed': []}}
    outcomes = {'a': {m: {'available': False, 'observed_games': 0, 'labels': {'in_check': None}} for m in ('2013-10', '2013-12')}}

    def run(out):
        return evaluate(roster, forecasts, out, '2013-10', '2013-12', 'personal_no_rating', protocol)

    window = run(outcomes)['overall']['windows']['2013-12']
    assert window['enrolled'] == 1 and window['unverified'] == 1 and window['brier']['incumbent'] is None
    with pytest.raises(ValueError, match='frozen roster'):
        run({})
    outcomes['a']['2013-12']['labels']['in_check'] = 0
    with pytest.raises(ValueError, match='unavailable endpoint'):
        run(outcomes)
