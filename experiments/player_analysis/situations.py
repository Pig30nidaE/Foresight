"""Descriptive position observations and explicitly limited tactical screening."""
from __future__ import annotations

import chess

from .contracts import DecisionRecord, GameRevision
from .contracts import SituationObservation

SITUATION_CAPABILITIES = {
    "time_pressure": {"support": "supported", "reason": "Known pre-move clocks under a supported base-plus-increment rule only; provisional threshold."},
    "iqp_actor": {"support": "supported", "reason": "Geometric isolated queen pawn, distinguished by side."},
    "iqp_opponent": {"support": "supported", "reason": "Geometric isolated queen pawn, distinguished by side."},
    "greek_gift_candidate": {"support": "candidate-only", "reason": "Legal checking bishop capture of the h-pawn with king on g-file castled square; neither tactical soundness nor exhaustive recall is established."},
    "greek_gift": {"support": "unsupported", "reason": "True tactical identity and missed opportunities require engine or expert validation."},
    "sacrifice_compensation": {"support": "unsupported", "reason": "Compensation and unsound responses are not evaluated."},
}


def _iqp(board: chess.Board, color: chess.Color) -> bool:
    pawns = board.pieces(chess.PAWN, color)
    return any(chess.square_file(sq) == 3 and not any(
        abs(chess.square_file(other) - 3) == 1 for other in pawns
    ) for sq in pawns)


def _candidate(board: chess.Board, move: chess.Move) -> bool:
    target = chess.H7 if board.turn == chess.WHITE else chess.H2
    king = chess.G8 if board.turn == chess.WHITE else chess.G1
    return (move in board.legal_moves and move.to_square == target
            and board.piece_type_at(move.from_square) == chess.BISHOP
            and board.piece_type_at(target) == chess.PAWN
            and board.color_at(target) != board.turn
            and board.king(not board.turn) == king and board.gives_check(move))


def detect_situations(game: GameRevision, decision: DecisionRecord, config: dict) -> list[SituationObservation]:
    def observation(situation, role, stage, kind, truth, related=(), **evidence):
        return SituationObservation(decision.revision_id, decision.ply, decision.actor, situation,
                                    role, stage, kind, truth, tuple(related), evidence)

    observations = []
    known_clock = (decision.clock_before is not None and game.base_seconds is not None
                   and game.increment_seconds is not None and game.base_seconds >= 0
                   and game.increment_seconds >= 0 and decision.clock_before >= 0
                   and game.clock_rule == "chess.com_simple_fischer")
    threshold = (max(config["time_pressure_floor_seconds"],
                     game.base_seconds * config["time_pressure_fraction"],
                     game.increment_seconds * config["time_pressure_increment_multiplier"])
                 if known_clock else None)
    observations.append(observation("time_pressure", "actor", "decision", "position",
                                    decision.clock_before <= threshold if known_clock else None,
                                    clock_before=decision.clock_before, threshold_seconds=threshold,
                                    clock_rule=game.clock_rule))
    try:
        if decision.revision_id != game.revision_id or not 1 <= decision.ply <= len(game.moves):
            raise ValueError("decision does not identify a move in this revision")
        board = chess.Board(decision.before_fen)
        if game.moves[decision.ply - 1] != decision.actual_uci:
            raise ValueError("decision move does not match game")
        if decision.color.casefold() != ("white" if board.turn else "black"):
            raise ValueError("decision color does not match side to move")
        actual = chess.Move.from_uci(decision.actual_uci)
        if actual not in board.legal_moves:
            raise ValueError("illegal actual move")
    except ValueError as exc:
        for name, role in (("iqp_actor", "actor"), ("iqp_opponent", "opponent"),
                           ("greek_gift_candidate", "actor"), ("greek_gift", "actor")):
            observations.append(observation(name, role, "opportunity", "position", None, reason=str(exc)))
        return observations

    observations.append(observation("iqp_actor", "actor", "decision", "position", _iqp(board, board.turn)))
    observations.append(observation("iqp_opponent", "opponent", "decision", "position", _iqp(board, not board.turn)))
    candidates = [move for move in board.legal_moves if _candidate(board, move)]
    played = actual in candidates
    observations.append(observation("greek_gift_candidate", "actor", "opportunity", "candidate", bool(candidates),
                                    moves=[move.uci() for move in candidates], screening="geometric-only"))
    observations.append(observation("greek_gift_candidate", "actor", "played", "action", played,
                                    (decision.ply,), move=actual.uci(), screening="geometric-only"))
    observations.append(observation("greek_gift", "actor", "opportunity", "tactical", None,
                                    reason="Candidate requires engine or expert validation; noncandidates have unmeasured misses.",
                                    candidate=bool(candidates)))
    if played:
        board.push(actual)
        reply = None
        if decision.ply < len(game.moves):
            try:
                reply = chess.Move.from_uci(game.moves[decision.ply])
                if reply not in board.legal_moves:
                    reply = None
            except ValueError:
                pass
        if reply is None:
            observations.append(observation("greek_gift_candidate", "opponent", "response", "action", None,
                                            (decision.ply,), reason="No observed legal reply"))
        else:
            accepted = reply.to_square == actual.to_square and board.is_capture(reply)
            observations.append(observation("greek_gift_candidate", "opponent", "response", "action", accepted,
                                            (decision.ply, decision.ply + 1), move=reply.uci(),
                                            response="accept" if accepted else "decline"))
            board.push(reply)
            followup = None
            if decision.ply + 1 < len(game.moves):
                try:
                    followup = chess.Move.from_uci(game.moves[decision.ply + 1])
                    if followup not in board.legal_moves:
                        followup = None
                except ValueError:
                    pass
            observations.append(observation("greek_gift_candidate", "actor", "followup", "action",
                                            True if followup is not None else None,
                                            (decision.ply, decision.ply + 1, decision.ply + 2) if followup else
                                            (decision.ply, decision.ply + 1),
                                            move=followup.uci() if followup else None))
    return observations
