"""Descriptive, deliberately non-diagnostic B0 report for the P1 pilot."""
from __future__ import annotations

import hashlib
import math
import random
from collections import Counter, defaultdict

import chess

from .contracts import SCHEMA_VERSION


def _unique(records, key, label):
    found = {}
    for record in records:
        k = key(record)
        if k in found and found[k] != record:
            raise ValueError(f"contradictory {label}: {k}")
        found[k] = record
    return found


def _clean_scope(value, sensitive):
    if isinstance(value, dict):
        return {str(k): _clean_scope(v, sensitive) for k, v in value.items()
                if not any(part in str(k).casefold() for part in ("username", "user_name"))}
    if isinstance(value, (list, tuple)):
        return [_clean_scope(v, sensitive) for v in value]
    if isinstance(value, str):
        for name in sensitive:
            if name:
                import re
                value = re.sub(re.escape(name), "[redacted]", value, flags=re.IGNORECASE)
    return value


def _interval(rows, replicates, seed):
    # Resample entire games, including clusters without an evaluated decision.
    groups = defaultdict(list)
    for game, weight, mistake in rows:
        groups[game].append((weight, mistake))
    keys = sorted(groups)
    evaluated_clusters = sum(any(mistake is not None for _, mistake in group)
                             for group in groups.values())
    if len(keys) < 3:
        return {"lower": None, "upper": None, "reason": "fewer_than_three_game_clusters",
                "clusters": len(keys), "evaluated_clusters": evaluated_clusters, "replicates_used": 0}
    if evaluated_clusters < 3:
        return {"lower": None, "upper": None, "reason": "fewer_than_three_evaluated_game_clusters",
                "clusters": len(keys), "evaluated_clusters": evaluated_clusters, "replicates_used": 0}
    if replicates <= 0:
        return {"lower": None, "upper": None, "reason": "bootstrap_disabled",
                "clusters": len(keys), "evaluated_clusters": evaluated_clusters, "replicates_used": 0}
    rng = random.Random(seed)
    estimates = []
    for _ in range(replicates):
        numerator = denominator = 0.0
        for _ in keys:
            for weight, mistake in groups[rng.choice(keys)]:
                if mistake is not None:
                    numerator += weight * mistake
                    denominator += weight
        if denominator:
            estimates.append(numerator / denominator)
    if not estimates:
        return {"lower": None, "upper": None, "reason": "no_evaluated_bootstrap_samples",
                "clusters": len(keys), "evaluated_clusters": evaluated_clusters, "replicates_used": 0}
    estimates.sort()
    def quantile(q):
        index = (len(estimates) - 1) * q
        lo = int(index)
        hi = min(lo + 1, len(estimates) - 1)
        return estimates[lo] + (index - lo) * (estimates[hi] - estimates[lo])
    return {"lower": quantile(.025), "upper": quantile(.975), "reason": None,
            "clusters": len(keys), "evaluated_clusters": evaluated_clusters, "replicates_used": len(estimates),
            "replicates_without_evaluated_decisions": replicates - len(estimates)}


def build_report(games, decisions, assessments, observations, actor, policy, scope) -> dict:
    """Build a case-study report; observations and failures are never imputed."""
    games = _unique(games, lambda g: g.revision_id, "game revisions")
    canonical = {}
    for game in games.values():
        key = (game.platform, game.source_game_id)
        if key in canonical and canonical[key] != game.revision_id:
            raise ValueError(f"conflicting active revisions for {key}")
        canonical[key] = game.revision_id
    decisions = _unique(decisions, lambda d: (d.revision_id, d.ply, d.actor), "decisions")
    by_position = {}
    for key, decision in decisions.items():
        game = games.get(decision.revision_id)
        if game is None or decision.ply < 1 or decision.ply > len(game.moves):
            raise ValueError(f"decision has stale revision or ply: {key}")
        if game.moves[decision.ply - 1] != decision.actual_uci:
            raise ValueError(f"decision actual move differs from source: {key}")
        if decision.color not in ("white", "black") or decision.actor != getattr(game, decision.color):
            raise ValueError(f"decision actor does not match game color: {key}")
        pos = (decision.revision_id, decision.ply)
        if pos in by_position and by_position[pos] != decision:
            raise ValueError(f"conflicting decision actors: {pos}")
        by_position[pos] = decision
    by_game = defaultdict(dict)
    for (revision, ply), decision in by_position.items():
        by_game[revision][ply] = decision
    for revision, positions in by_game.items():
        game = games[revision]
        board = chess.Board(game.initial_fen)
        last_ply = max(positions)
        for ply, uci in enumerate(game.moves, 1):
            if ply > last_ply:
                break
            decision = positions.get(ply)
            if decision is not None:
                color = "white" if board.turn == chess.WHITE else "black"
                if decision.color != color:
                    raise ValueError(f"decision color differs from board turn: {(revision, ply)}")
                if decision.before_fen != board.fen(en_passant="fen"):
                    raise ValueError(f"decision position differs from source: {(revision, ply)}")
            try:
                move = board.parse_uci(uci)
            except ValueError as exc:
                raise ValueError(f"illegal source move at {(revision, ply)}") from exc
            board.push(move)
    assessments = _unique(assessments, lambda a: (a.revision_id, a.ply, a.actor), "assessments")
    policies = {a.policy_id for a in assessments.values()}
    if len(policies) > 1:
        raise ValueError("report requires a single reference assessment policy")
    for key, assessment in assessments.items():
        if key not in decisions:
            raise ValueError(f"assessment has stale revision, ply or actor: {key}")
        if not math.isfinite(assessment.selection_probability) or not 0 < assessment.selection_probability <= 1:
            raise ValueError(f"invalid selection_probability: {key}")
        if assessment.actual is not None and assessment.actual.get("uci") != decisions[key].actual_uci:
            raise ValueError(f"assessment actual move differs from source: {key}")
        if assessment.expected_score_loss is not None and not math.isfinite(assessment.expected_score_loss):
            raise ValueError(f"invalid expected score loss: {key}")
    observations = _unique(observations, lambda o: (o.revision_id, o.ply, o.actor, o.situation, o.role, o.stage, o.kind), "observations")
    for obs in observations.values():
        key = (obs.revision_id, obs.ply, obs.actor)
        if key not in decisions:
            raise ValueError(f"observation has stale revision, ply or actor: {key}")
        if obs.truth is not None and type(obs.truth) is not bool:
            raise ValueError(f"invalid observation truth: {key}")
        if any(p < 1 or p > len(games[obs.revision_id].moves) for p in obs.related_plies):
            raise ValueError(f"observation has stale related ply: {key}")
    target = {k: d for k, d in decisions.items() if d.actor == actor}
    target_games = {d.revision_id for d in target.values()}
    if any(actor not in (games[r].white, games[r].black) for r in target_games):
        raise ValueError("target decision actor is not a player in its game")
    min_games = policy.get("min_games", 5)
    min_opportunities = policy.get("min_opportunities", 20)
    alpha, beta = policy.get("alpha", 1.0), policy.get("beta", 1.0)
    replicates, seed = policy.get("bootstrap_replicates", 200), policy.get("seed", 0)
    if min_games < 1 or min_opportunities < 1 or alpha <= 0 or beta <= 0 or replicates < 0:
        raise ValueError("invalid report policy")

    def summarize(keys):
        rows, evidence = [], []
        statuses = Counter()
        evaluated = mistakes = 0
        weight_sum = weighted_mistakes = weighted_loss = loss_weight = 0.0
        expected_sum = expected_weight = 0.0
        for key in sorted(keys):
            a = assessments.get(key)
            statuses[a.status if a else "not_selected"] += 1
            valid = a is not None and a.status == "ok" and a.mistake is not None
            weight = 1 / a.selection_probability if a else 0.0
            rows.append((key[0], weight, int(a.mistake) if valid else None))
            item = {"revision_id": key[0], "ply": key[1], "assessment_status": a.status if a else "not_selected",
                    "selection_probability": a.selection_probability if a else None,
                    "missing_reason": ("not_selected" if a is None else a.status if a.status != "ok"
                                       else "missing_mistake_label" if a.mistake is None else None)}
            if valid:
                evaluated += 1
                mistakes += int(a.mistake)
                weight_sum += weight
                weighted_mistakes += weight * a.mistake
                item["mistake"] = a.mistake
                item["expected_score_loss"] = a.expected_score_loss
            if a and a.status == "ok" and a.expected_score_loss is not None:
                weighted_loss += weight * a.expected_score_loss
                loss_weight += weight
            if a and a.status == "ok" and a.actual and a.actual.get("expected_score") is not None:
                expected_sum += weight * a.actual["expected_score"]
                expected_weight += weight
            evidence.append(item)
        game_ids = {key[0] for key in keys}
        outcomes = Counter()
        for rev in game_ids:
            g = games[rev]
            if g.status != "ok" or g.result not in ("1-0", "0-1", "1/2-1/2"):
                outcomes["unknown"] += 1
            elif g.result == "1/2-1/2":
                outcomes["draw"] += 1
            elif (g.result == "1-0") == (g.white == actor):
                outcomes["win"] += 1
            else:
                outcomes["loss"] += 1
        w, d, l, u = (outcomes[x] for x in ("win", "draw", "loss", "unknown"))
        reasons = []
        if len(game_ids) < min_games:
            reasons.append("fewer_than_minimum_games")
        if len(keys) < min_opportunities:
            reasons.append("fewer_than_minimum_opportunities")
        if not evaluated:
            reasons.append("no_evaluated_decisions")
        return {"games": len(game_ids), "opportunities": len(keys), "evaluated": evaluated,
                "unevaluated": len(keys) - evaluated, "assessment_statuses": dict(sorted(statuses.items())),
                "observed_mistakes": mistakes, "inverse_probability_weight_sum": weight_sum,
                "weighted_mistake_rate": weighted_mistakes / weight_sum if weight_sum else None,
                "beta_smoothed_empirical_mistake_rate": ((alpha + weighted_mistakes) / (alpha + beta + weight_sum)) if weight_sum else None,
                "weighted_mean_expected_score_loss": weighted_loss / loss_weight if loss_weight else None,
                "loss_weight_sum": loss_weight,
                "weighted_mean_engine_actual_expected_score": expected_sum / expected_weight if expected_weight else None,
                "engine_expected_score_weight_sum": expected_weight,
                "mistake_rate_95ci_game_cluster_bootstrap": _interval(rows, replicates, seed),
                "actual_outcomes": {"wins": w, "draws": d, "losses": l, "unknown": u,
                                    "known_games": w + d + l, "score": (w + .5 * d) / (w + d + l) if w + d + l else None},
                "descriptive_abstention_reasons": reasons,
                "weakness_claim": "abstain",
                "weakness_claim_reasons": reasons + ["independent_expert_and_future_validation_required"],
                "evidence": evidence}

    groups = defaultdict(dict)
    for obs in observations.values():
        if obs.actor == actor:
            group = (obs.situation, obs.role, obs.stage, obs.kind)
            groups[group][(obs.revision_id, obs.ply, obs.actor)] = obs
    situation_reports = []
    for group, records in sorted(groups.items()):
        counts = Counter("unknown" if o.truth is None else "true" if o.truth else "false" for o in records.values())
        # An absent observation is unknown, not a negative.
        counts["unknown"] += len(target) - len(records)
        true_keys = [key for key, obs in records.items() if obs.truth is True]
        summary = summarize(true_keys)
        summary.update({"situation": group[0], "role": group[1], "stage": group[2], "kind": group[3],
                        "denominator": {"true": counts["true"], "false": counts["false"], "unknown": counts["unknown"],
                                        "total_decisions": len(target)},
                        "observation_evidence": [{"revision_id": o.revision_id, "ply": o.ply, "truth": o.truth,
                                                  "related_plies": list(o.related_plies)} for o in sorted(records.values(), key=lambda o: (o.revision_id, o.ply))]})
        situation_reports.append(summary)
    sensitive = {actor} | {name for g in games.values() for name in (g.white, g.black)}
    overall = summarize(target)
    return {"schema_version": SCHEMA_VERSION, "report_version": "b0-descriptive-v1",
            "status": "insufficient_data" if overall["descriptive_abstention_reasons"] else "descriptive_only",
            "actor_pseudonym": hashlib.sha256(actor.encode()).hexdigest()[:24],
            "scope": _clean_scope(scope, sensitive), "policy": dict(policy),
            "reference_policy_id": next(iter(policies), None),
            "limitations": ["single_case_study_not_generalizable", "engine_agreement_not_expert_quality",
                            "beta_smoothed_rate_is_not_an_adjusted_personal_effect",
                            "sampling_weights_do_not_validate_situation_detection_or_correct_failed_assessments",
                            "not_full_history_latency_or_production_evidence"],
            "overall": overall, "situations": situation_reports}
