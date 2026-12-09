from dataclasses import replace

import pytest

from experiments.player_analysis.contracts import Assessment
from experiments.player_analysis.metrics import binary_metrics, compare_assessments


def assessment(ply, status="ok", loss=.2, mistake=True, policy="E0"):
    return Assessment("rev", ply, "actor", policy, status,
                      best={"mate": 2}, expected_score_loss=loss, mistake=mistake)


def test_comparison_reports_missing_invalid_and_engine_agreement():
    ref = [assessment(1), assessment(2), assessment(3, status="error")]
    cand = [assessment(1, loss=.3, mistake=False, policy="E1"),
            assessment(3, policy="E1"), assessment(4, policy="E1")]
    result = compare_assessments(ref, cand)
    assert result["interpretation"] == "engine_agreement_not_expert_quality"
    assert result["reference_only"] == result["candidate_only"] == 1
    assert result["paired_count"] == 2 and result["valid_pairs"] == 1
    assert result["invalid_status_pairs"] == 1
    assert result["expected_score_loss_mae"] == pytest.approx(.1)
    assert result["mistake_disagreement_rate"] == 1
    assert result["reference"]["statuses"]["error"] == 1
    assert result["reference"]["mate_assessments"] == 3


def test_comparison_deduplicates_but_rejects_conflicts():
    a = assessment(1)
    assert compare_assessments([a, a], [a])["paired_count"] == 1
    with pytest.raises(ValueError):
        compare_assessments([a, replace(a, mistake=False)], [])


def test_weighted_binary_metrics_and_missing_class():
    m = binary_metrics([1, 0, 1], [.9, .8, .2], [2, 1, 1])
    assert m["brier"] == pytest.approx((2 * .1**2 + .8**2 + .8**2) / 4)
    assert m["roc_auc"] == pytest.approx(2 / 3)
    assert m["pr_auc"] == pytest.approx((2 / 3) + (1 / 3) * .75)
    assert binary_metrics([1], [.9])["missing_class"] == "negative"
    assert binary_metrics([], [])["missing_class"] == "both"
    assert binary_metrics([1], [0])["log_loss_reason"] == "infinite_for_certain_wrong_prediction"
    with pytest.raises(ValueError):
        binary_metrics([1], [.5], [0])
