"""Bounded engine-audited tactical screens; not independent expert labels."""
from __future__ import annotations

from dataclasses import asdict, replace

import chess

from .contracts import DecisionRecord, GameRevision, SituationObservation
from .situations import _candidate

TACTICAL_CAPABILITIES = {
    "reference": "engine agreement only; thresholds provisional, not expert-validated",
    "greek_gift": "checking bishop captures on h7/h2 with an opposing pawn and king on g8/g1 only; candidate recall unmeasured",
    "sacrifice": "bounded material investment screen using legal captures of the moved piece and the forced-move PV; general sacrifices and delays beyond the horizon unsupported",
    "uncertainty": "unstable/error assessments and insufficient PV are unknown; unrecognized noncandidates are not negatives",
}
TACTICAL_VERSION = "tactical-engine-audit-v1"
_VALUES = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3,
           chess.ROOK: 5, chess.QUEEN: 9, chess.KING: 0}


def _captured_square(board, move):
    if board.is_en_passant(move):
        return move.to_square + (-8 if board.turn == chess.WHITE else 8)
    return move.to_square


def _material(board, color):
    return sum(value * (len(board.pieces(piece, color)) - len(board.pieces(piece, not color)))
               for piece, value in _VALUES.items())


def _sound(assessment, threshold):
    if assessment.status != "ok" or assessment.expected_score_loss is None:
        return None
    return assessment.expected_score_loss <= threshold


def _record(game, ply, board, move):
    color = "white" if board.turn else "black"
    return DecisionRecord(game.revision_id, ply, game.white if board.turn else game.black,
                          color, board.fen(en_passant="fen"), move.uci(), None, None,
                          None, "unknown", "tactical-counterfactual")


def _assess_candidate(game, decision, candidate, evaluator):
    # A distinct revision prevents a counterfactual from becoming real game evidence.
    from .contracts import stable_hash
    revision = stable_hash({"revision": game.revision_id, "ply": decision.ply,
                            "candidate": candidate.uci(), "kind": "tactical-counterfactual"})
    hypothetical = replace(game, revision_id=revision,
                           moves=tuple(game.moves[:decision.ply - 1]) + (candidate.uci(),))
    hypothetical_decision = replace(decision, revision_id=revision, actual_uci=candidate.uci())
    assessment = evaluator.assess(hypothetical, hypothetical_decision)
    return {"candidate_uci": candidate.uci(), "original_revision_id": game.revision_id,
            "original_ply": decision.ply, "counterfactual_revision_id": revision,
            "search_policy": dict(evaluator.policy), "assessment": asdict(assessment)}


def _investment(board, move, assessment, horizon):
    """Return a conservative offer/PV material screen, never a complete sacrifice detector."""
    mover = board.turn
    before = _material(board, mover)
    captured = board.piece_at(_captured_square(board, move)) if board.is_capture(move) else None
    gained = _VALUES[captured.piece_type] if captured else 0
    after = board.copy(stack=True)
    after.push(move)
    offered_piece = after.piece_at(move.to_square)
    offers = []
    if offered_piece:
        for reply in after.legal_moves:
            if after.is_capture(reply) and _captured_square(after, reply) == move.to_square:
                if _VALUES[offered_piece.piece_type] > gained:
                    offers.append(reply.uci())
    pv = (assessment.actual or {}).get("pv", []) if assessment else []
    pv_board = board.copy(stack=True)
    pv_valid = bool(pv) and pv[0] == move.uci()
    consumed = 0
    minimum = 0
    if pv_valid:
        for uci in pv[:horizon + 1]:
            try:
                pv_move = chess.Move.from_uci(uci)
                if pv_move not in pv_board.legal_moves:
                    pv_valid = False
                    break
                pv_board.push(pv_move)
            except ValueError:
                pv_valid = False
                break
            consumed += 1
            minimum = min(minimum, _material(pv_board, mover) - before)
    delayed = pv_valid and minimum < 0
    complete = pv_valid and (consumed >= horizon + 1 or pv_board.is_game_over())
    candidate = True if offers or delayed else None
    return candidate, {"legal_capture_offers": offers, "immediate_capture_value": gained,
                       "pv_material_minimum": minimum if pv_valid else None,
                       "pv_plies_examined": consumed, "pv_complete_through_horizon": complete,
                       "max_horizon": horizon,
                       "reason": "candidate recall unmeasured" if candidate is None else "material investment screen"}


def audit_tactical_decision(game: GameRevision, decision: DecisionRecord, evaluator, config: dict) -> list[SituationObservation]:
    """Audit this decision and any immediately preceding offer using a started evaluator.

    Config keys: sound_loss_threshold (actor expected-score units) and
    max_horizon (number of PV plies after the investment, at least one).
    """
    threshold = config["sound_loss_threshold"]
    horizon = config["max_horizon"]
    if not 0 <= threshold <= 1 or not isinstance(horizon, int) or horizon < 1:
        raise ValueError("invalid tactical audit configuration")
    if decision.revision_id != game.revision_id or not 1 <= decision.ply <= len(game.moves):
        raise ValueError("decision does not identify a move in revision")
    board = chess.Board(game.initial_fen)
    previous_board = None
    for uci in game.moves[:decision.ply - 1]:
        previous_board = board.copy(stack=True)
        board.push_uci(uci)
    if (board.fen(en_passant="fen") != decision.before_fen
            or game.moves[decision.ply - 1] != decision.actual_uci
            or decision.color.casefold() != ("white" if board.turn else "black")):
        raise ValueError("decision does not match reconstructed history")
    actual = chess.Move.from_uci(decision.actual_uci)
    if actual not in board.legal_moves:
        raise ValueError("illegal actual move")
    observations = []

    def emit(name, role, stage, kind, truth, related=(), **evidence):
        observations.append(SituationObservation(game.revision_id, decision.ply, decision.actor,
                            name, role, stage, kind, truth, tuple(related), evidence, TACTICAL_VERSION))

    candidates = sorted((move for move in board.legal_moves if _candidate(board, move)), key=lambda m: m.uci())
    audits = [_assess_candidate(game, decision, move, evaluator) for move in candidates]
    statuses = [_sound_from_evidence(item, threshold) for item in audits]
    opportunity = True if True in statuses else (False if statuses and all(s is False for s in statuses) else None)
    emit("greek_gift_engine", "actor", "opportunity", "tactical", opportunity,
         candidates=audits, candidate_recall="incomplete-unmeasured", scope="audited-candidate-set-only",
         threshold=threshold)
    played = actual in candidates
    emit("greek_gift_engine", "actor", "played", "action", played if candidates else None,
         (decision.ply,), move=actual.uci(), candidate_recall="incomplete-unmeasured")
    if played:
        _emit_continuation(game, decision, board, actual, emit)

    if previous_board is not None:
        previous_move = chess.Move.from_uci(game.moves[decision.ply - 2])
        previous_decision = _record(game, decision.ply - 1, previous_board, previous_move)
        previous_assessment = evaluator.assess(game, previous_decision)
        current_assessment = evaluator.assess(game, decision)
        prior_gift = _candidate(previous_board, previous_move)
        if prior_gift:
            accepted = board.is_capture(actual) and _captured_square(board, actual) == previous_move.to_square
            emit("greek_gift_engine", "defender", "response", "action", accepted,
                 (decision.ply - 1, decision.ply), move=actual.uci(),
                 response="accept" if accepted else "decline", offered_move=previous_move.uci(),
                 offer_assessment=asdict(previous_assessment))
            emit("greek_gift_engine", "defender", "response_quality", "engine-quality",
                 _sound(current_assessment, threshold), (decision.ply,),
                 assessment=asdict(current_assessment), search_policy=dict(evaluator.policy), threshold=threshold)
        investment, details = _investment(previous_board, previous_move, previous_assessment, horizon)
        compensation = (_sound(previous_assessment, threshold)
                        if investment and details["pv_complete_through_horizon"] else None)
        emit("opponent_sacrifice_engine", "opponent", "investment", "candidate", investment,
             (decision.ply - 1,), move=previous_move.uci(), **details)
        emit("opponent_sacrifice_engine", "opponent", "compensation", "engine-quality", compensation,
             (decision.ply - 1,), assessment=asdict(previous_assessment), search_policy=dict(evaluator.policy),
             threshold=threshold, classification="provisional-engine-threshold")
        if investment:
            accepted = board.is_capture(actual) and _captured_square(board, actual) == previous_move.to_square
            emit("opponent_sacrifice_engine", "defender", "response", "action", accepted,
                 (decision.ply - 1, decision.ply), move=actual.uci(),
                 response="accept" if accepted else "decline")
            emit("opponent_sacrifice_engine", "defender", "response_quality", "engine-quality",
                 _sound(current_assessment, threshold), (decision.ply,),
                 assessment=asdict(current_assessment), search_policy=dict(evaluator.policy), threshold=threshold)
    # Include a terminal or truncated offer even when no defender decision exists.
    if decision.ply == len(game.moves):
        actual_assessment = evaluator.assess(game, decision)
        investment, details = _investment(board, actual, actual_assessment, horizon)
        if investment:
            emit("opponent_sacrifice_engine", "actor", "investment", "candidate", True,
                 (decision.ply,), move=actual.uci(), **details)
            emit("opponent_sacrifice_engine", "actor", "compensation", "engine-quality",
                 _sound(actual_assessment, threshold) if details["pv_complete_through_horizon"] else None,
                 (decision.ply,), assessment=asdict(actual_assessment),
                 search_policy=dict(evaluator.policy), threshold=threshold,
                 classification="provisional-engine-threshold")
            after = board.copy(stack=True)
            after.push(actual)
            emit("opponent_sacrifice_engine", "opponent", "response", "action", None,
                 (decision.ply,), response="no-reply", terminal=after.is_game_over())
    return observations


def _sound_from_evidence(evidence, threshold):
    assessment = evidence["assessment"]
    loss = assessment["expected_score_loss"]
    return loss <= threshold if assessment["status"] == "ok" and loss is not None else None


def _emit_continuation(game, decision, board, actual, emit):
    after = board.copy(stack=True)
    after.push(actual)
    if decision.ply >= len(game.moves):
        emit("greek_gift_engine", "opponent", "response", "action", None, (decision.ply,),
             response="no-reply", terminal=after.is_game_over())
        return
    reply = chess.Move.from_uci(game.moves[decision.ply])
    if reply not in after.legal_moves:
        raise ValueError("illegal recorded response")
    accepted = after.is_capture(reply) and _captured_square(after, reply) == actual.to_square
    emit("greek_gift_engine", "opponent", "response", "action", accepted,
         (decision.ply, decision.ply + 1), move=reply.uci(), response="accept" if accepted else "decline")
    after.push(reply)
    if decision.ply + 1 >= len(game.moves):
        emit("greek_gift_engine", "actor", "followup", "action", None,
             (decision.ply, decision.ply + 1), move=None, terminal=after.is_game_over())
        return
    followup = chess.Move.from_uci(game.moves[decision.ply + 1])
    if followup not in after.legal_moves:
        raise ValueError("illegal recorded followup")
    emit("greek_gift_engine", "actor", "followup", "action", True,
         (decision.ply, decision.ply + 1, decision.ply + 2), move=followup.uci())
