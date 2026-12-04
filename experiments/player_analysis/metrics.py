"""Descriptive metrics for the isolated engine-comparison pilot."""
from __future__ import annotations

import math
from collections import Counter


def _unique(records):
    result = {}
    for record in records:
        key = (record.revision_id, record.ply, record.actor)
        if key in result and result[key] != record:
            raise ValueError(f"contradictory assessments for {key}")
        result[key] = record
    return result


def compare_assessments(reference, candidate) -> dict:
    """Compare engine agreement, not independent expert quality."""
    ref, cand = _unique(reference), _unique(candidate)
    common = ref.keys() & cand.keys()
    valid = [(ref[k], cand[k]) for k in sorted(common)
             if ref[k].status == cand[k].status == "ok"]
    losses = [abs(a.expected_score_loss - b.expected_score_loss) for a, b in valid
              if a.expected_score_loss is not None and b.expected_score_loss is not None]
    mistakes = [(a.mistake, b.mistake) for a, b in valid
                if a.mistake is not None and b.mistake is not None]
    def summary(records):
        statuses = Counter(r.status for r in records.values())
        mate = sum(1 for r in records.values() if any(
            isinstance(side, dict) and side.get("mate") is not None
            for side in (r.best, r.actual)))
        return {"statuses": dict(sorted(statuses.items())), "mate_assessments": mate}
    return {
        "interpretation": "engine_agreement_not_expert_quality",
        "reference": summary(ref), "candidate": summary(cand),
        "reference_count": len(ref), "candidate_count": len(cand),
        "paired_count": len(common), "valid_pairs": len(valid),
        "reference_only": len(ref.keys() - cand.keys()),
        "candidate_only": len(cand.keys() - ref.keys()),
        "invalid_status_pairs": len(common) - len(valid),
        "loss_pairs": len(losses),
        "expected_score_loss_mae": sum(losses) / len(losses) if losses else None,
        "mistake_pairs": len(mistakes),
        "mistake_disagreement_rate": (sum(a != b for a, b in mistakes) / len(mistakes)
                                       if mistakes else None),
    }


def binary_metrics(labels, probabilities, weights=None) -> dict:
    """Weighted Brier, log loss, average precision (PR-AUC), and ROC AUC."""
    labels, probabilities = list(labels), list(probabilities)
    weights = [1.0] * len(labels) if weights is None else list(weights)
    if len(labels) != len(probabilities) or len(labels) != len(weights):
        raise ValueError("labels, probabilities and weights must have equal lengths")
    for y, p, w in zip(labels, probabilities, weights):
        if y not in (0, 1) or not math.isfinite(p) or not 0 <= p <= 1 or not math.isfinite(w) or w <= 0:
            raise ValueError("invalid binary label, probability or weight")
    total = sum(weights)
    pos = sum(w for y, w in zip(labels, weights) if y == 1)
    neg = total - pos
    result = {"count": len(labels), "weight_sum": total,
              "positive_weight": pos, "negative_weight": neg,
              "brier": None, "log_loss": None, "pr_auc": None, "roc_auc": None,
              "missing_class": None, "log_loss_reason": None,
              "pr_auc_definition": "weighted_average_precision"}
    if not total:
        result["missing_class"] = "both"
        result["log_loss_reason"] = "no_observations"
        return result
    result["brier"] = sum(w * (p - y) ** 2 for y, p, w in zip(labels, probabilities, weights)) / total
    if any((y == 1 and p == 0) or (y == 0 and p == 1) for y, p in zip(labels, probabilities)):
        result["log_loss_reason"] = "infinite_for_certain_wrong_prediction"
    else:
        result["log_loss"] = -sum(w * (math.log(p) if y else math.log1p(-p))
                                  for y, p, w in zip(labels, probabilities, weights)) / total
    if not pos or not neg:
        result["missing_class"] = "positive" if not pos else "negative"
        return result
    ranked = sorted(zip(probabilities, labels, weights), reverse=True)
    tp = fp = ap = concordant = 0.0
    i = 0
    while i < len(ranked):
        j = i
        group_pos = group_neg = 0.0
        while j < len(ranked) and ranked[j][0] == ranked[i][0]:
            _, y, w = ranked[j]
            if y:
                group_pos += w
            else:
                group_neg += w
            j += 1
        tp += group_pos
        fp += group_neg
        ap += (group_pos / pos) * tp / (tp + fp)
        concordant += group_pos * (neg - fp + group_neg / 2)
        i = j
    result["pr_auc"] = ap
    result["roc_auc"] = concordant / (pos * neg)
    return result
