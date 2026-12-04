"""Position-only risk inputs, independent of the move and its outcome."""
from __future__ import annotations

import math
import chess

from .situations import _iqp


def predecision_features(game, decision, config=None):
    policy = (config or {}).get("situations", config or {})
    board = chess.Board(decision.before_fen)
    actor = board.turn
    values = {chess.PAWN: 1, chess.KNIGHT: 3, chess.BISHOP: 3, chess.ROOK: 5, chess.QUEEN: 9}
    own = sum(len(board.pieces(piece, actor)) * value for piece, value in values.items())
    other = sum(len(board.pieces(piece, not actor)) * value for piece, value in values.items())
    rating = game.white_rating if actor == chess.WHITE else game.black_rating
    opponent = game.black_rating if actor == chess.WHITE else game.white_rating
    base, inc, clock = game.base_seconds, game.increment_seconds, decision.clock_before
    known = (base is not None and inc is not None and clock is not None
             and base >= 0 and inc >= 0 and clock >= 0
             and game.clock_rule == "chess.com_simple_fischer")
    threshold = max(policy.get("time_pressure_floor_seconds", 10.0),
                    (base or 0) * policy.get("time_pressure_fraction", 0.1),
                    (inc or 0) * policy.get("time_pressure_increment_multiplier", 2.0))
    return {
        "actor_rating": rating if rating is not None else 0,
        "opponent_rating": opponent if opponent is not None else 0,
        "actor_rating_missing": int(rating is None), "opponent_rating_missing": int(opponent is None),
        "log_base_seconds": math.log1p(base) if base is not None and base >= 0 else 0,
        "log_increment_seconds": math.log1p(inc) if inc is not None and inc >= 0 else 0,
        "clock_fraction": clock / base if known and base > 0 else 0,
        "clock_missing": int(not known or base == 0), "log_ply": math.log1p(decision.ply),
        "material_balance": own - other, "total_material": own + other,
        "legal_moves": board.legal_moves.count(), "in_check": int(board.is_check()),
        "piece_count": len(board.piece_map()), "iqp_actor": int(_iqp(board, actor)),
        "iqp_opponent": int(_iqp(board, not actor)),
        "time_pressure": int(known and clock <= threshold), "time_pressure_unknown": int(not known),
    }
