"""Foresight game review: compare the best and played move at the same root.

The engine score is an objective, rating-independent estimate, not a player
win probability or a reproduction of another service's accuracy model.
"""
from __future__ import annotations

import io
import math
import os
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from enum import Enum
from typing import Callable, Literal

import chess
import chess.engine
import chess.pgn

from app.core.config import settings
from app.shared.services import opening_db
from app.shared.services.pgn_parser import validate_pgn_structure
from app.ml.review_engine import ReviewEngine
from app.ml.review_engine_pool import ReviewEnginePool, review_engine_key
from app.ml.stockfish import find_stockfish

REVIEW_POLICY_VERSION = "review-v21"
PREVIEW_DEPTH = 8
REVIEW_DEPTHS = (12, 18, 24)
DEFAULT_REVIEW_DEPTH = 12
SEARCH_NODES = {PREVIEW_DEPTH: 20_000, 12: 100_000, 18: 600_000, 24: 2_000_000}
PRECISION_NODES = {12: 1_200_000, 18: 2_000_000, 24: 2_000_000}
WDL_MODEL = "stockfish-native"
MAX_GAME_PLIES = 600
MAX_PGN_LENGTH = 200_000
ReviewPhase = Literal["preview", "refining"]


STOCKFISH_PATH = find_stockfish()


class MoveTier(str, Enum):
    """Internal search bands, retained for v14 refinement decisions."""
    T2 = "T2"
    T3 = "T3"
    T4 = "T4"
    T5 = "T5"
    T6 = "T6"


class MoveGrade(str, Enum):
    BRILLIANT = "brilliant"
    GREAT = "great"
    BEST = "best"
    EXCELLENT = "excellent"
    GOOD = "good"
    INACCURACY = "inaccuracy"
    MISTAKE = "mistake"
    MISS = "miss"
    BLUNDER = "blunder"
    BOOK = "book"
    FORCED = "forced"


_ANNOTATIONS = {
    MoveGrade.BRILLIANT: "!!",
    MoveGrade.GREAT: "!",
    MoveGrade.INACCURACY: "?!",
    MoveGrade.MISTAKE: "?",
    MoveGrade.MISS: "?",
    MoveGrade.BLUNDER: "??",
}


@dataclass(frozen=True)
class EngineLine:
    uci: str
    san: str
    rank: int
    score: chess.engine.Score
    depth: int
    wdl: chess.engine.Wdl
    pv: tuple[chess.Move, ...]
    pv_san: str

    @property
    def expected_score(self) -> float:
        return self.wdl.expectation()

    def to_dict(self) -> dict:
        return {
            "uci": self.uci,
            "san": self.san,
            "rank": self.rank,
            "cp": self.score.score(),
            "mate": self.score.mate(),
            "depth": self.depth,
            "wdl": {"wins": self.wdl.wins, "draws": self.wdl.draws, "losses": self.wdl.losses},
            "expected_score": self.expected_score,
            "pv": [move.uci() for move in self.pv],
            "pv_san": self.pv_san,
        }


@dataclass(frozen=True)
class AnalyzedMove:
    halfmove: int
    move_number: int
    color: str
    san: str
    uci: str
    fen_before: str
    fen_after: str
    top_moves: list[EngineLine]
    played: EngineLine | None
    tier: MoveGrade | None
    expected_score_loss: float | None
    quality_loss: float | None
    cp_loss: int | None
    is_only_best: bool = False
    sacrifice_value: int = 0
    uncertainty: str | None = None
    refined: bool = False

    def to_dict(self) -> dict:
        return {
            "halfmove": self.halfmove,
            "move_number": self.move_number,
            "color": self.color,
            "san": self.san,
            "uci": self.uci,
            "fen_before": self.fen_before,
            "fen_after": self.fen_after,
            "top_moves": [line.to_dict() for line in self.top_moves],
            "played": self.played.to_dict() if self.played else None,
            "tier": self.tier.value if self.tier else None,
            "annotation": _ANNOTATIONS.get(self.tier),
            "expected_score_loss": self.expected_score_loss,
            "quality_loss": self.quality_loss,
            "cp_loss": self.cp_loss,
            "user_move_rank": self.played.rank if self.played else 0,
            "is_only_best": self.is_only_best,
            "sacrifice_value": self.sacrifice_value,
            "uncertainty": self.uncertainty,
            "refined": self.refined,
        }


@dataclass
class PlayerAnalysisResult:
    username: str
    color: str
    analyzed_moves: list[AnalyzedMove]
    total_moves: int = field(init=False)
    tier_counts: dict[str, int] = field(init=False)
    tier_percentages: dict[str, float] = field(init=False)
    unclassified_moves: int = field(init=False)
    avg_cp_loss: float | None = field(init=False)
    accuracy: float | None = field(init=False)

    def __post_init__(self) -> None:
        self.total_moves = len(self.analyzed_moves)
        self.tier_counts = {grade.value: 0 for grade in MoveGrade}
        cp_losses: list[int] = []
        for move in self.analyzed_moves:
            if move.tier is not None:
                self.tier_counts[move.tier.value] += 1
            if move.cp_loss is not None:
                cp_losses.append(move.cp_loss)
        classified = sum(self.tier_counts.values())
        self.unclassified_moves = self.total_moves - classified
        self.tier_percentages = {
            tier: round(100.0 * count / classified, 1) if classified else 0.0
            for tier, count in self.tier_counts.items()
        }
        self.avg_cp_loss = round(sum(cp_losses) / len(cp_losses), 1) if cp_losses else None
        self.accuracy = _compute_accuracy(self.analyzed_moves)


@dataclass(frozen=True)
class BothPlayersAnalysisResult:
    game_id: str
    depth: int
    white_analysis: PlayerAnalysisResult
    black_analysis: PlayerAnalysisResult
    opening: dict
    engine: str
    nodes_budget: int


def _compute_accuracy(moves: list[AnalyzedMove]) -> float | None:
    """Foresight accuracy: exponentially penalize mean scored quality loss.

    Exclude opening, forced and uncertain moves; no scored decision means N/A.
    """
    losses = [m.quality_loss for m in moves
              if m.tier not in (None, MoveGrade.BOOK, MoveGrade.FORCED) and m.quality_loss is not None]
    if not losses:
        return None
    mean_loss = sum(losses) / len(losses)
    floor = math.exp(-4.0)
    return round(100.0 * (math.exp(-4.0 * mean_loss) - floor) / (1.0 - floor), 1)


def _determine_tier(loss: float, is_best: bool) -> MoveTier:
    # Search stability bands are deliberately independent of displayed grades.
    if is_best:
        return MoveTier.T2
    if loss <= 0.05:
        return MoveTier.T3
    if loss <= 0.10:
        return MoveTier.T4
    if loss <= 0.25:
        return MoveTier.T5
    return MoveTier.T6


@dataclass(frozen=True)
class _Quality:
    tier: MoveTier
    expected_loss: float
    quality_loss: float
    cp_loss: int | None


def _assess_scores(
    best: chess.engine.Score, played: chess.engine.Score, best_ep: float, played_ep: float,
) -> _Quality | None:
    if played > best or played_ep > best_ep:
        return None
    expected_loss = round(best_ep - played_ep, 4)
    best_cp, played_cp = best.score(), played.score()
    cp_loss = best_cp - played_cp if best_cp is not None and played_cp is not None else None
    penalty = expected_loss
    if cp_loss is not None:
        # Native WDL saturates in decisive positions. A conservative CP floor
        # distinguishes deterioration there without inventing a lost-win chance.
        penalty = max(penalty, min(0.25, max(0, cp_loss - 50) / 1500))
    elif best_cp is not None and (played.mate() or 0) < 0:
        penalty = max(penalty, 0.15)
    penalty = round(penalty, 4)
    equivalent = best == played or (cp_loss is not None and cp_loss <= 20 and expected_loss <= 0.01)
    return _Quality(_determine_tier(penalty, equivalent), expected_loss, penalty, cp_loss)


def _decision_grade(
    best: chess.engine.Score, played: chess.engine.Score, best_ep: float, quality: _Quality,
) -> MoveGrade:
    """Grade the decision's impact without changing the accuracy penalty."""
    raw, loss, cp = quality.expected_loss, quality.quality_loss, quality.cp_loss
    played_ep = round(best_ep - raw, 4)
    best_mate, played_mate = best.mate() or 0, played.mate() or 0
    # A blunder loses a viable result catastrophically. Dropping a win to a
    # draw is a mistake, or a miss if the opponent just handed over that win.
    if played_mate < 0 and best_mate >= 0 and (
        (played_mate >= -3 and best_ep >= 0.35) or best_ep >= 0.90
    ):
        return MoveGrade.BLUNDER
    if best_mate > 0 and played.score() is not None and played.score() <= -250 and played_ep <= 0.05:
        return MoveGrade.BLUNDER

    if cp is not None:
        best_cp, played_cp = best.score(), played.score()
        if (best_ep >= 0.90 and played_ep <= 0.20 and raw >= 0.75 and cp >= 300
                and best_cp >= 125 and played_cp <= -100):
            return MoveGrade.BLUNDER
        if best_ep >= 0.45 and played_ep <= 0.05 and cp >= 550 and played_cp <= -450:
            return MoveGrade.BLUNDER
        if best_cp > -250 and played_cp < 250 and cp >= 150:
            return MoveGrade.MISTAKE
        # A big CP gap between two overwhelming wins (or losses) can have
        # little practical impact. Use the Lichess curve only as a cross-check
        # on CP-only downgrades, never to replace the engine's WDL or accuracy.
        if cp >= 80 and ((played_cp >= 250 and played_ep >= 0.995) or (best_cp <= -250 and best_ep <= 0.005)):
            impact = _practical_score(best_cp) - _practical_score(played_cp)
            if impact <= 0.10 and loss > 0.12:
                return MoveGrade.INACCURACY
            if impact <= 0.05 and loss <= 0.10:
                return MoveGrade.EXCELLENT if loss <= 0.025 else MoveGrade.GOOD
        # Native WDL is very steep near the boundary between draw and win.
        if cp < 80 and loss > 0.12:
            return MoveGrade.INACCURACY
        if cp >= 80 and loss <= 0.12:
            return MoveGrade.INACCURACY

    if quality.tier == MoveTier.T2 and raw <= 0.01:
        return MoveGrade.BEST
    if loss <= 0.025:
        return MoveGrade.EXCELLENT
    if loss <= 0.05:
        return MoveGrade.GOOD
    if loss <= 0.12:
        return MoveGrade.INACCURACY
    return MoveGrade.MISTAKE


def _practical_score(cp: int) -> float:
    return 1 / (1 + math.exp(-0.00368208 * max(-1000, min(1000, cp))))


def _assess_info(best: chess.engine.InfoDict, played: chess.engine.InfoDict, color: chess.Color) -> _Quality | None:
    return _assess_scores(
        best["score"].pov(color), played["score"].pov(color),
        best["wdl"].pov(color).expectation(), played["wdl"].pov(color).expectation(),
    )


def _line_from_info(board: chess.Board, info: chess.engine.InfoDict, rank: int) -> EngineLine | None:
    if (not info.get("pv") or "score" not in info or "depth" not in info or "wdl" not in info
            or info.get("lowerbound") or info.get("upperbound")):
        return None
    pv = tuple(info["pv"])
    if pv[0] not in board.legal_moves:
        return None
    try:
        pv_san = board.variation_san(pv)
    except ValueError:
        return None
    score = info["score"].pov(board.turn)
    return EngineLine(
        uci=pv[0].uci(), san=board.san(pv[0]), rank=rank, score=score,
        depth=info["depth"], wdl=info["wdl"].pov(board.turn),
        pv=pv, pv_san=pv_san,
    )


def _search_limit(depth: int, max_nodes: int) -> chess.engine.Limit:
    return chess.engine.Limit(depth=depth, nodes=min(SEARCH_NODES[depth], max_nodes))


def _precision_limit(depth: int, max_nodes: int) -> chess.engine.Limit:
    return chess.engine.Limit(depth=max(22, depth + 4), nodes=min(PRECISION_NODES[depth], max_nodes))


_PIECE_VALUES = (0, 1, 3, 3, 5, 9, 0)


def _material_balance(board: chess.Board, color: chess.Color) -> int:
    return sum(_PIECE_VALUES[piece] * (chess.popcount(board.pieces_mask(piece, color))
                                      - chess.popcount(board.pieces_mask(piece, not color)))
               for piece in range(chess.PAWN, chess.KING))


def _material_gain(board: chess.Board, move: chess.Move) -> int:
    captured = board.piece_type_at(move.to_square)
    gain = _PIECE_VALUES[captured] if captured else int(board.is_en_passant(move))
    return gain + (_PIECE_VALUES[move.promotion] - 1 if move.promotion else 0)


def _exchange_gain(board: chess.Board, capture: chess.Move) -> int:
    """Static exchange on one square. Force the first capture, then let either side stop."""
    gain = _material_gain(board, capture)
    board.push(capture)
    # Recompute legal attackers after every removal (pins, checks, x-rays).
    # Least valuable first keeps the swap linear even in crowded positions.
    reply = min(board.generate_legal_captures(to_mask=chess.BB_SQUARES[capture.to_square]),
                key=lambda m: _PIECE_VALUES[board.piece_type_at(m.from_square)] or 100, default=None)
    if reply:
        gain -= max(0, _exchange_gain(board, reply))
    board.pop()
    return gain


@dataclass(frozen=True, slots=True)
class _PieceOffer:
    """An apparent offer still warrants a global comparison, even if it isn't a sacrifice."""
    investment: int
    wins_material: bool = False


def _delayed_investment(board: chess.Board, position: chess.Board, pv: tuple[chess.Move, ...],
                        targets: int) -> int:
    """An intermezzo delays acceptance of the original offer by one move."""
    if len(pv) < 5:
        return 0
    target = pv[3].to_square
    if (not targets & chess.BB_SQUARES[target] or target in (pv[2].from_square, pv[2].to_square) or pv[3].promotion
            or (target != pv[0].to_square and not position.is_attacked_by(position.turn, target))):
        return 0
    # Consume the scratch position only after testing immediate captures.
    position.push(pv[1])
    position.push(pv[2])
    if not position.is_capture(pv[3]):
        return 0
    position.push(pv[3])
    loss = _material_balance(board, board.turn) - _material_balance(position, board.turn)
    if loss < 2:
        return 0
    recovery = _exchange_gain(position, pv[4]) if position.is_capture(pv[4]) else _material_gain(position, pv[4])
    remaining = loss - max(0, recovery)
    return remaining if remaining >= 2 else 0


def _safe_recovery(position: chess.Board, capture: chess.Move, cost: int,
                   before: chess.Board | None = None) -> tuple[int, int]:
    """Separate independent compensation from a newly opened capture on another square."""
    position.push(capture)
    color = position.turn
    destinations = position.occupied_co[not color] | (chess.BB_RANK_8 if color else chess.BB_RANK_1)
    recovery = revealed = 0
    for response in position.generate_legal_moves(to_mask=destinations & ~chess.BB_SQUARES[capture.to_square]):
        if _material_gain(position, response) < max(2, recovery + 1):
            continue
        gain = _exchange_gain(position, response)
        if gain <= recovery:
            continue
        if before is not None and not response.promotion:
            # The opponent's capture may have deflected a defender or opened
            # a line. Check the gain with that defender still in place.
            if not before.is_legal(response) or _exchange_gain(before, response) < gain:
                revealed = max(revealed, gain)
                continue
        recovery = gain
        if recovery >= cost - 1:
            break
    position.pop()
    return recovery, revealed


def _can_save_piece(board: chess.Board, move: chess.Move, target: int) -> bool:
    """Was losing a piece avoidable before this move, including both arms of a fork?"""
    origin = move.from_square if target == move.to_square else target
    if not board.is_attacked_by(not board.turn, origin):
        return True
    position = board.copy(stack=False)
    position.push(chess.Move.null())
    threatened = 0
    for capture in position.generate_legal_captures(to_mask=chess.BB_SQUARES[origin]):
        if _exchange_gain(position, capture) >= 2:
            threatened |= position.attacks_mask(capture.from_square)
    if not threatened:
        return True
    position.pop()

    # A check evasion, saving the queen in a fork, or selling a trapped
    # piece for a pawn needn't be voluntary. Try escapes, defenses and
    # countercaptures, without charging unrelated hanging pieces.
    threatened &= board.occupied_co[board.turn] & ~(board.pawns | board.kings)
    for alternative in board.generate_legal_moves():
        if alternative == move:
            continue
        credit = _material_gain(board, alternative)
        position.push(alternative)
        at_risk = (threatened | chess.BB_SQUARES[alternative.to_square]) & ~(position.pawns | position.kings)
        if not any(_exchange_gain(position, reply) - credit >= 2
                   for reply in position.generate_legal_captures(to_mask=at_risk)):
            return True
        position.pop()
    return False


def _piece_offer(board: chess.Board, pv: tuple[chess.Move, ...]) -> _PieceOffer | None:
    """Find a piece offer, even when best defense declines or interposes a move."""
    if len(pv) < 2:
        return None
    move = pv[0]
    position = board.copy(stack=False)
    position.push(move)
    targets = position.occupied_co[board.turn] & ~(position.pawns | position.kings)
    credit = _material_gain(board, move)
    if not targets or credit > _PIECE_VALUES[chess.QUEEN] - 2:
        return None
    # A pawn as compensation does not turn rook-for-minor into an even trade.
    piece_credit = credit - int(board.piece_type_at(move.to_square) == chess.PAWN or board.is_en_passant(move))
    offered = stale = 0
    forced = wins_material = False
    prior = passed = None
    for capture in position.generate_legal_captures(to_mask=targets):
        target = capture.to_square
        value = _PIECE_VALUES[position.piece_type_at(target)]
        immediate = value - credit
        if capture.promotion or immediate < max(2, offered + 1):
            continue
        pawn = position.piece_type_at(capture.from_square) == chess.PAWN
        exchange = value if pawn else _exchange_gain(position, capture)
        if exchange - piece_credit < max(2, offered + 1):
            continue
        if target != move.to_square and board.move_stack:
            if prior is None:
                prior = board.copy(stack=1)
                prior.pop()
            # It is a repeated offer only if the earlier capture was already
            # profitable, including any independent reply on another square.
            if (prior.piece_at(target) == position.piece_at(target) and prior.is_legal(capture)
                    and _exchange_gain(prior, capture) >= 2 and _safe_recovery(prior, capture, value)[0] < value - 1):
                stale |= chess.BB_SQUARES[target]
                continue
        # Deflecting a defender by offering the moved piece is a tactic.
        # Leaving a different piece en prise while attacking another one is
        # an exchange if accepting it allows immediate, safe compensation.
        direct = target == move.to_square
        if direct and passed is None:
            # Passing in check would leave the defender unable to recapture
            # anywhere except on the checking line. Use the pre-check position.
            if position.is_check():
                passed = board
            else:
                passed = position.copy(stack=False)
                passed.push(chess.Move.null())
        recovery, revealed = _safe_recovery(position, capture, immediate, passed if direct else None)
        # Recapturing on the offered square and elsewhere are alternatives,
        # not two moves the player can make in the same turn.
        loss = min(exchange - piece_credit, immediate - recovery)
        if loss < 2:
            continue
        # An immediate net rook or more (e.g. opening a line to a queen)
        # is a material-winning tactic. A smaller deflection still qualifies.
        if revealed - immediate >= _PIECE_VALUES[chess.ROOK]:
            wins_material = True
        elif not _can_save_piece(board, move, target):
            forced = True
            stale |= chess.BB_SQUARES[target]
        else:
            offered = max(offered, loss)

    if offered:
        return _PieceOffer(offered)
    delayed = _delayed_investment(board, position, pv, targets & ~stale)
    if delayed:
        if _can_save_piece(board, move, pv[3].to_square):
            return _PieceOffer(delayed)
        forced = True
    if wins_material or forced:
        return _PieceOffer(0, wins_material)
    return None


def _tactical_punishment(board: chess.Board, played: EngineLine) -> bool:
    """Concrete forcing punishment in the best defense of the actual move."""
    if len(played.pv) < 4:
        return False
    position = board.copy(stack=False)
    position.push(played.pv[0])
    reply = played.pv[1]
    if not (position.is_capture(reply) or position.gives_check(reply)):
        return False
    offer = _piece_offer(position, played.pv[1:])
    if offer and (offer.investment or offer.wins_material):
        return True
    color = position.turn
    before = _material_balance(position, color)
    checks = 0
    for ply, move in enumerate(played.pv[1:7]):
        if position.turn == color and position.gives_check(move):
            checks += 1
        position.push(move)
        if position.turn == color:
            gain = _material_balance(position, color) - before
            if (ply == 1 and gain >= 3) or (checks >= 2 and gain >= 2):
                return True
    return False


def _move_grade(board: chess.Board, best: EngineLine, played: EngineLine, quality: _Quality) -> MoveGrade:
    grade = _decision_grade(best.score, played.score, best.expected_score, quality)
    if (grade == MoveGrade.MISTAKE and quality.cp_loss is not None and quality.cp_loss >= 150
            and quality.expected_loss >= 0.35 and best.expected_score >= 0.35
            and played.expected_score <= 0.02 and played.score.score() <= -200
            and _tactical_punishment(board, played)):
        return MoveGrade.BLUNDER
    return grade


def _delayed_sacrifice_payoff(board: chess.Board, line: EngineLine) -> bool:
    """A major investment followed by a forcing bridge and actual material recovery."""
    pv = line.pv
    if (len(pv) < 5 or pv[1].to_square != pv[0].to_square
            or board.piece_type_at(pv[0].from_square) not in (chess.ROOK, chess.QUEEN)):
        return False
    color = board.turn
    position = board.copy(stack=False)
    before = _material_balance(position, color)
    position.push(pv[0])
    if not position.is_capture(pv[1]):
        return False
    position.push(pv[1])
    if before - _material_balance(position, color) < 4 or position.is_capture(pv[2]):
        return False
    bridge = pv[2]
    forcing = position.gives_check(bridge)
    position.push(bridge)
    if not forcing:
        king = position.king(not color)
        attacked = position.attacks(bridge.to_square)
        major = position.pieces_mask(chess.QUEEN, not color) | position.pieces_mask(chess.ROOK, not color)
        forcing = king is not None and any(
            square in attacked and chess.BB_SQUARES[square] & chess.between(king, bridge.to_square)
            and position.is_pinned(not color, square) for square in chess.scan_forward(major)
        )
    if not forcing:
        return False
    for move in pv[3:6]:
        position.push(move)
        if position.turn == color and _material_balance(position, color) >= before:
            return True
        if position.is_checkmate() and position.turn != color:
            return True
    return False


def _changes_outcome(best: float, other: float) -> bool:
    """A clear win becomes at most a draw, or a viable defense becomes a loss."""
    return (best >= 0.90 and other <= 0.55) or (best >= 0.45 and other <= 0.10)


def _has_score_margin(best: EngineLine, second: EngineLine, cp_margin: int) -> bool:
    # Native WDL can change abruptly near equality; corroborate with CP or mate.
    best_cp, second_cp = best.score.score(), second.score.score()
    if best_cp is not None and second_cp is not None:
        return best_cp - second_cp >= cp_margin
    return (best.score.mate() or 0) > 0 or (second.score.mate() or 0) < 0


def _quiet_tactic(board: chess.Board, line: EngineLine) -> Literal["quiet", "tempo", "net"] | None:
    """Distinguish a routine escape from a defense that creates a new threat."""
    if len(line.pv) < 5:
        return None
    move = line.pv[0]
    if move.promotion or board.is_capture(move) or board.is_castling(move) or board.gives_check(move):
        return None
    color = board.turn
    if not board.is_check() and not board.is_attacked_by(not color, move.from_square):
        return "quiet"
    piece = board.piece_type_at(move.from_square)
    if piece == chess.KING:
        return None

    old_attacks = board.attacks_mask(move.from_square)
    board.push(move)
    try:
        new_attacks = board.attacks_mask(move.to_square) & ~old_attacks
        major = (board.queens | board.rooks) & new_attacks & board.occupied_co[not color]
        if any(_PIECE_VALUES[board.piece_type_at(sq)] > _PIECE_VALUES[piece] for sq in chess.scan_forward(major)):
            return "tempo"
        # A retreat can also support a rook or queen on an empty entry
        # square next to the enemy king. Require a decisive engine gap below.
        king = board.king(not color)
        ring = chess.BB_KING_ATTACKS[king] & new_attacks & ~board.occupied
        support = (board.queens | board.rooks) & board.occupied_co[color] & ~chess.BB_SQUARES[move.to_square]
        if any(board.attackers_mask(color, sq) & support for sq in chess.scan_forward(ring)):
            return "net"
        return None
    finally:
        board.pop()


def _is_great(board: chess.Board, best: EngineLine, second: EngineLine, offer: _PieceOffer | None) -> bool:
    """A tactical find, not a routine recapture or a forced material loss."""
    best_cp, other_cp = best.score.score(), second.score.score()
    decisive = _changes_outcome(best.expected_score, second.expected_score)
    if offer is not None:
        # A major material gain can be decisive even when both lines saturate WDL.
        return offer.wins_material and (
            (decisive and _has_score_margin(best, second, 150))
            or (best.expected_score >= 0.90 and best_cp is not None and other_cp is not None
                and best_cp - other_cp >= 150)
        )
    tactic = _quiet_tactic(board, best)
    if not tactic:
        return False
    if (tactic == "tempo" and round(best.expected_score - second.expected_score, 4) >= 0.12
            and best_cp is not None and other_cp is not None and best_cp - other_cp >= 80):
        return True
    return decisive and _has_score_margin(best, second, 250)


def _is_brilliant(board: chess.Board, played: EngineLine, alternative: EngineLine, sacrifice: int) -> bool:
    """A voluntary investment on a globally best-equivalent line."""
    if sacrifice >= 4 and played.expected_score >= 0.90 and _delayed_sacrifice_payoff(board, played):
        return True
    other_cp = alternative.score.score()
    if sacrifice >= 5 and 0 < (played.score.mate() or 0) <= 5:
        # A major sacrifice forcing the shortest mate from material parity
        # or worse is a concrete finish even when another mating line exists.
        if _material_balance(board, board.turn) <= 0:
            return True
        if (alternative.score.mate() or 0) <= 0 and (other_cp is None or other_cp < 300):
            return True

    # A sound sacrifice need not be the only good move. Stockfish's WDL
    # saturates early, so distinguish a safe winning alternative from a second
    # sacrifice or a modest advantage. In sparse endings require a real choice.
    if (alternative.score.mate() or 0) > 0:
        return False
    if other_cp is not None and other_cp >= 250 and alternative.expected_score >= 0.98:
        other_offer = _piece_offer(board, alternative.pv)
        if not other_offer or not other_offer.investment:
            return False
    pieces = board.occupied & ~(board.pawns | board.kings)
    if chess.popcount(pieces) <= (2 if board.queens else 4):
        return played.rank == 1 and round(played.expected_score - alternative.expected_score, 4) >= 0.12
    return True


_InfoRound = tuple[chess.engine.InfoDict, ...]
_PreviewNeighbors = tuple[AnalyzedMove | None, AnalyzedMove | None]


def _completed_rounds(
    engine: ReviewEngine,
    board: chess.Board,
    limit: chess.engine.Limit,
    count: int,
    game_token: object | None,
    roots: list[chess.Move] | None = None,
    stop_when: Callable[[dict[int, _InfoRound]], bool] | None = None,
) -> dict[int, _InfoRound]:
    """Keep full exact iterations, not the last (possibly mixed-depth) UCI snapshot."""
    pending: dict[int, list[chess.engine.InfoDict | None]] = {}
    rounds: dict[int, _InfoRound] = {}

    def accept(info: chess.engine.InfoDict) -> bool:
        if not info.get("pv") or not all(key in info for key in ("depth", "score", "wdl")):
            return False
        rank, depth = info.get("multipv", 1), info["depth"]
        if not 1 <= rank <= count:
            return False
        if rank == 1:
            pending[depth] = [None] * count
        slots = pending.get(depth)
        if slots is None:
            return False  # stale tail of a previous completed iteration
        slots[rank - 1] = None if info.get("lowerbound") or info.get("upperbound") else info
        if all(line is not None for line in slots):
            lines = tuple(line for line in slots if line is not None)
            if (len({line["pv"][0] for line in lines}) == count
                    and all(a["score"].pov(board.turn) >= b["score"].pov(board.turn)
                            for a, b in zip(lines, lines[1:]))):
                rounds[depth] = lines
                if stop_when is not None and stop_when(rounds):
                    return True
            del pending[depth]
        return False

    engine.collect_pv_infos(board, limit, multipv=count, root_moves=roots,
                            game=game_token, on_info=accept)
    return rounds


@dataclass(frozen=True)
class _RootEvaluation:
    lines: list[EngineLine]
    played: EngineLine | None
    quality: _Quality | None
    previous: _Quality | None = None
    uncertainty: str | None = None
    restricted: bool = False


def _root_evaluation(
    board: chess.Board, candidates: _InfoRound, actual: chess.engine.InfoDict | None,
    quality: _Quality | None = None, previous: _Quality | None = None,
) -> _RootEvaluation:
    lines = [line for rank, info in enumerate(candidates, 1)
             if (line := _line_from_info(board, info, rank)) is not None]
    played = None
    if actual is not None:
        uci = actual["pv"][0].uci()
        played = next((line for line in lines if line.uci == uci), None)
        if played is None:
            played = _line_from_info(board, actual, 0)
    if not lines or lines[0].rank != 1 or played is None:
        return _RootEvaluation(lines, played, None, uncertainty="missing_evaluation")
    if quality is None:
        return _RootEvaluation(lines, played, None, uncertainty="inconsistent_search")
    return _RootEvaluation(lines, played, quality, previous)


def _compare_rounds(
    board: chess.Board, move: chess.Move, rounds: dict[int, _InfoRound],
    forced: dict[int, _InfoRound], paired: bool = False,
) -> _RootEvaluation | None:
    chosen = None
    previous = None
    for depth in sorted(rounds, reverse=True):
        candidates = rounds[depth]
        actual = next((line for line in candidates if line["pv"][0] == move), None)
        if actual is None and depth in forced and forced[depth][0]["pv"][0] == move:
            actual = forced[depth][0]
        if actual is None:
            continue
        quality = _assess_info(candidates[0], actual, board.turn)
        if quality is None:
            if chosen is None:
                return None  # repair a contradictory deepest comparison, don't hide it at a lower depth
            continue
        if chosen is None:
            chosen = candidates, actual, quality
        else:
            previous = quality
            break
    if chosen is None:
        return None
    candidates, actual, quality = chosen
    if paired and candidates[0]["pv"][0] != move:
        # The played move was deliberately included in the pair, not discovered
        # as a recommendation. Don't present it as the engine's second choice.
        candidates = candidates[:1]
    result = _root_evaluation(board, candidates, actual, quality, previous)
    return replace(result, restricted=paired) if result.quality is not None else None


def _search_root(
    engine: ReviewEngine, board: chess.Board, move: chess.Move,
    limit: chess.engine.Limit, legal_count: int, game_token: object | None, max_candidates: int,
) -> _RootEvaluation:
    rounds = _completed_rounds(engine, board, limit, min(max_candidates, legal_count), game_token)
    if not rounds:
        return _RootEvaluation([], None, None, uncertainty="missing_evaluation")
    deepest = max(rounds)
    latest = rounds[deepest]
    actual = next((line for line in latest if line["pv"][0] == move), None)
    forced: dict[int, _InfoRound] = {}
    common_limit = chess.engine.Limit(depth=deepest, nodes=limit.nodes)
    if actual is None:
        forced = _completed_rounds(engine, board, common_limit, 1, game_token, [move])
    result = _compare_rounds(board, move, rounds, forced)
    if result is not None:
        return result

    # Independent searches can disagree even at the same depth. Compare the
    # discovered best and played move together once, under the same node cap.
    best_move = latest[0]["pv"][0]
    if best_move != move:
        pairs = _completed_rounds(engine, board, common_limit, 2, game_token, [best_move, move])
        result = _compare_rounds(board, move, pairs, {}, paired=True)
        if result is not None:
            return result
    if actual is None and forced:
        actual = forced[max(forced)][0]
    return _root_evaluation(board, latest, actual)


def _stable_best(rounds: dict[int, _InfoRound], depth: int, window: int) -> bool:
    recent = sorted(rounds, reverse=True)[:window]
    return (len(recent) == window and recent[0] >= depth and recent[-1] >= depth - window + 1
            and len({rounds[d][0]["pv"][0] for d in recent}) == 1)


def _comfortable_quality(quality: _Quality) -> bool:
    loss, raw, cp = quality.quality_loss, quality.expected_loss, quality.cp_loss
    if quality.tier == MoveTier.T2:
        return cp is None or (cp <= 10 and raw <= 0.005)
    if quality.tier == MoveTier.T3:
        return loss <= 0.035 and (raw >= 0.02 or (cp is not None and cp >= 35))
    if quality.tier == MoveTier.T4:
        return 0.063 <= loss <= 0.087
    if quality.tier == MoveTier.T5:
        return loss >= 0.12 and raw <= 0.19
    return raw >= 0.35


def _confident_pair(
    rounds: dict[int, _InfoRound], board: chess.Board, move: chess.Move, depth: int, window: int,
) -> bool:
    recent = sorted(rounds, reverse=True)[:window]
    if len(recent) != window or recent[0] < depth or recent[-1] < depth - 2:
        return False
    qualities = []
    for d in recent:
        lines = rounds[d]
        actual = next((line for line in lines if line["pv"][0] == move), None)
        if actual is None:
            return False
        quality = _assess_info(lines[0], actual, board.turn)
        if quality is None or not _comfortable_quality(quality):
            return False
        qualities.append(quality)
    tier = qualities[0].tier
    if tier == MoveTier.T6 and recent[0] < depth + 1:
        return False
    return (all(q.tier == tier for q in qualities)
            and max(q.quality_loss for q in qualities) - min(q.quality_loss for q in qualities) <= 0.06)


def _safe_agreement(a: _RootEvaluation | None, b: _RootEvaluation | None) -> bool:
    if a is None or b is None or a.quality is None or b.quality is None:
        return False
    x, y = a.quality, b.quality
    if x.tier != y.tier or abs(x.expected_loss - y.expected_loss) > 0.06:
        return False
    if x.tier == MoveTier.T2:
        return not a.restricted and not b.restricted and a.played.rank == b.played.rank == 1
    if x.tier == MoveTier.T3 and min(x.expected_loss, y.expected_loss) <= 0.01:
        return False
    if x.tier == MoveTier.T6:
        # Severe grades require corroboration from the preceding iteration.
        return False
    if x.tier == MoveTier.T5 and max(x.expected_loss, y.expected_loss) >= 0.16:
        return False
    return x.cp_loss is None or y.cp_loss is None or abs(x.cp_loss - y.cp_loss) <= 75


def _preview_agreement(a: _RootEvaluation, seed: _RootEvaluation) -> bool:
    if _safe_agreement(a, seed):
        return True
    if a.quality is None or seed.quality is None or (a.restricted and a.played.rank == 1):
        return False
    # A global discovery may choose a different but practically equivalent
    # root from the shallow recommendation. Requiring both to rank the
    # played move first wastes a deep search for these verified near ties.
    return all(q.tier == MoveTier.T2 and q.expected_loss <= 0.005
               and (q.cp_loss is None or q.cp_loss <= 10) for q in (a.quality, seed.quality))


def _clear_mistake_agreement(a: _RootEvaluation, b: _RootEvaluation | None, depth: int) -> bool:
    if b is None or a.quality is None or b.quality is None or a.previous is None:
        return False
    x, y, previous = a.quality, b.quality, a.previous
    lost_mate = a.played.score.mate()
    minimum = 0.35 if lost_mate is not None and lost_mate < 0 else 0.55
    return (x.tier == y.tier == previous.tier == MoveTier.T6 and a.played.depth >= depth
            and min(x.expected_loss, y.expected_loss, previous.expected_loss) >= minimum
            and abs(x.expected_loss - y.expected_loss) <= 0.08
            and abs(x.expected_loss - previous.expected_loss) <= 0.04)


def _saturated_agreement(a: _RootEvaluation, b: _RootEvaluation | None) -> bool:
    # CP-only excellent moves are particularly sensitive to root changes.
    # Require a deeper independent discovery of the same alternative before
    # accepting this narrow interior of the tier without the maximum search.
    if b is None or a.quality is None or b.quality is None:
        return False
    x, y = a.quality, b.quality
    return (x.tier == y.tier == MoveTier.T3 and max(x.expected_loss, y.expected_loss) <= 0.005
            and x.cp_loss is not None and y.cp_loss is not None
            and 35 <= min(x.cp_loss, y.cp_loss) <= max(x.cp_loss, y.cp_loss) <= 95
            and abs(x.cp_loss - y.cp_loss) <= 20 and a.lines[0].uci == b.lines[0].uci)


def _decisive_near_best(result: _RootEvaluation | None) -> bool:
    # WDL can be almost unchanged even when the true best root differs by
    # enough centipawns to cross the T2/T3 boundary.
    return (result is not None and result.quality is not None
            and result.quality.tier in (MoveTier.T2, MoveTier.T3)
            and result.quality.expected_loss <= 0.04
            and (result.lines[0].expected_score <= 0.02 or result.lines[0].expected_score >= 0.98))


def _capped_cp_agreement(a: _RootEvaluation, b: _RootEvaluation) -> bool:
    if a.quality is None or b.quality is None:
        return False
    x, y = a.quality, b.quality
    # Both searches are well inside the CP-capped T5 tier. The precise CP
    # difference above the cap does not justify another search.
    return (x.tier == y.tier == MoveTier.T5
            and min(x.quality_loss, y.quality_loss) >= 0.23
            and max(x.expected_loss, y.expected_loss) <= 0.01)


def _preview_root(
    engine: ReviewEngine, board: chess.Board, move: chess.Move, legal_count: int,
    max_nodes: int, game_token: object | None, preview: AnalyzedMove | None,
) -> _RootEvaluation:
    if preview is None:
        return _search_root(engine, board, move, _search_limit(PREVIEW_DEPTH, max_nodes), legal_count, game_token, 3)
    quality = _preview_quality(preview)
    return _RootEvaluation(preview.top_moves, preview.played, quality,
                           restricted=len(preview.top_moves) < min(3, legal_count))


def _guided_root(
    engine: ReviewEngine, board: chess.Board, move: chess.Move,
    limit: chess.engine.Limit, game_token: object | None, seed: _RootEvaluation,
) -> _RootEvaluation | None:
    depth = limit.depth
    best = chess.Move.from_uci(seed.lines[0].uci) if seed.lines else None
    if best is None or best == move or (seed.quality is not None and seed.quality.tier == MoveTier.T2):
        discovery = _completed_rounds(
            engine, board, chess.engine.Limit(depth=depth + 3, nodes=limit.nodes), 1, game_token,
            stop_when=lambda rounds: _stable_best(rounds, depth, 2),
        )
        if discovery:
            best = discovery[max(discovery)][0]["pv"][0]
            if best == move:
                return _compare_rounds(board, move, discovery, {})
    if best is None or best == move:
        return None
    # An asynchronous early stop may leave additional entries in the engine's
    # hash before UCI acknowledges it. Do not reuse that state for a new pair.
    paired = _completed_rounds(
        engine, board, chess.engine.Limit(depth=depth + 4, nodes=limit.nodes), 2, object(), [best, move],
        stop_when=lambda rounds: _confident_pair(rounds, board, move, depth, 2),
    )
    return _compare_rounds(board, move, paired, {}, paired=True)


def _stable_alternative(
    rounds: dict[int, _InfoRound], board: chess.Board, alternative: chess.Move,
    minimum_depth: int = 16, cp_span: int = 40, expected_span: float = 0.035,
) -> bool:
    latest = max(rounds)
    if latest < minimum_depth:
        return False
    recent = [rounds.get(d) for d in range(latest - 3, latest + 1)]
    if any(not lines or lines[0]["pv"][0] != alternative for lines in recent):
        return False
    cp = [lines[0]["score"].pov(board.turn).score() for lines in recent]
    expected = [lines[0]["wdl"].pov(board.turn).expectation() for lines in recent]
    return (all(value is not None for value in cp) and max(cp) - min(cp) <= cp_span
            and max(expected) - min(expected) <= expected_span)


def _corroborated_comparison(result: _RootEvaluation | None) -> bool:
    if result is None or result.quality is None or result.previous is None:
        return False
    q, previous = result.quality, result.previous
    return (q.tier == previous.tier and q.tier != MoveTier.T2
            and abs(q.expected_loss - previous.expected_loss) <= 0.035
            and (q.expected_loss > 0.01 or q.cp_loss is not None and previous.cp_loss is not None
                 and abs(q.cp_loss - previous.cp_loss) <= 50))


def _precision_root(
    engine: ReviewEngine, board: chess.Board, move: chess.Move,
    limit: chess.engine.Limit, minimum_depth: int,
    verify_best_depth: int | None = None,
    paired_hint: tuple[chess.Move, _RootEvaluation] | None = None,
    early_best: Callable[[dict[int, _InfoRound]], bool] | None = None,
    early_pair: Callable[[dict[int, _InfoRound]], bool] | None = None,
    preview_seed: _RootEvaluation | None = None,
) -> _RootEvaluation | None:
    alternative_hint = (chess.Move.from_uci(preview_seed.lines[0].uci)
                        if preview_seed is not None and preview_seed.lines else None)
    # Cold single-PV discovery and a cold paired-root search avoid inheriting a
    # misleading narrow root or incomparable scores from the preview.
    def discovery_confirmed(rounds: dict[int, _InfoRound]) -> bool:
        if early_best is not None and early_best(rounds):
            return True
        required = (verify_best_depth if verify_best_depth is not None
                    and rounds[max(rounds)][0]["pv"][0] == move else minimum_depth)
        return _stable_best(rounds, required, 3)

    shortened = False

    def confirm(rounds: dict[int, _InfoRound]) -> bool:
        nonlocal shortened
        if discovery_confirmed(rounds):
            return True
        if (alternative_hint is not None and alternative_hint != move
                and _stable_alternative(rounds, board, alternative_hint)):
            shortened = True
            return True
        return False

    def compare(discovery: dict[int, _InfoRound]) -> _RootEvaluation | None:
        if not discovery:
            return None
        discovered = discovery[max(discovery)][0]
        best = discovered["pv"][0]
        if best == move:
            return _compare_rounds(board, move, discovery, {})
        if paired_hint is not None and best == paired_hint[0]:
            return paired_hint[1]

        def pair_confirmed(rounds: dict[int, _InfoRound]) -> bool:
            if early_pair is not None and max(discovery) >= 16 and early_pair(rounds):
                return True
            if (preview_seed is not None and not shortened
                    and (_globally_confirmed_pair(rounds, board, move, discovered, preview_seed.quality)
                         or _independent_cp_t3(rounds, board, move, discovered, preview_seed))):
                return True
            required = minimum_depth
            if verify_best_depth is not None:
                lines = rounds[max(rounds)]
                actual = next((line for line in lines if line["pv"][0] == move), None)
                if actual is not None:
                    quality = _assess_info(lines[0], actual, board.turn)
                    if quality is not None and (quality.tier in (MoveTier.T2, MoveTier.T6)
                            or (quality.tier == MoveTier.T3 and quality.expected_loss <= 0.005)):
                        required = max(required, verify_best_depth)
            return _confident_pair(rounds, board, move, required, 3)

        paired = _completed_rounds(
            engine, board, limit, 2, object(), [best, move], stop_when=pair_confirmed,
        )
        return _compare_rounds(board, move, paired, {}, paired=True)

    discovery = _completed_rounds(engine, board, limit, 1, object(), stop_when=confirm)
    result = compare(discovery)
    if not shortened or _corroborated_comparison(result):
        return result
    # A near tie or unstable pair cannot validate a shortened discovery.
    # Restore the independent search; keep a pair only if its alternative holds.
    checked = _completed_rounds(engine, board, limit, 1, object(), stop_when=discovery_confirmed)
    if checked and result is not None and checked[max(checked)][0]["pv"][0] == alternative_hint:
        return result
    shortened = False
    return compare(checked)


def _independent_review_root(
    engine: ReviewEngine, board: chess.Board, move: chess.Move,
    limit: chess.engine.Limit, seed: _RootEvaluation,
) -> _RootEvaluation | None:
    """Find the unrestricted root, reserving the full budget for uncertain comparisons."""
    hint = chess.Move.from_uci(seed.lines[0].uci) if seed.lines else None
    sensitive = (seed.quality is not None and hint is not None and seed.quality.cp_loss is not None
                 and not (_wdl_saturated(seed.lines[0].expected_score, 0.005)
                          and _wdl_saturated(seed.played.expected_score, 0.005)))
    # A likely near-tie with a different preview root needs global discovery
    # at full precision. Starting an abbreviated search would often repeat it.
    near_alternative = (seed.quality is not None and hint != move
                        and seed.quality.tier in (MoveTier.T2, MoveTier.T3))
    reduced = sensitive and not near_alternative
    discovery_limit = chess.engine.Limit(depth=limit.depth, nodes=min(limit.nodes, 900_000)) if reduced else limit
    shortened = False
    gap = _leading_cp_gap(seed.lines)
    minimum_depth = 14 if hint == move and gap is not None and gap >= 40 else 16

    def confirmed(rounds: dict[int, _InfoRound]) -> bool:
        nonlocal shortened
        shortened = _stable_alternative(rounds, board, hint, minimum_depth=minimum_depth,
                                        cp_span=35, expected_span=0.025)
        return shortened

    discovery = _completed_rounds(
        engine, board, discovery_limit, 1, object(), stop_when=confirmed if reduced else None,
    )
    if not discovery:
        return None

    def compare(rounds: dict[int, _InfoRound]) -> _RootEvaluation | None:
        best = rounds[max(rounds)][0]["pv"][0]
        if best == move:
            return _compare_rounds(board, move, rounds, {})
        paired = _completed_rounds(engine, board, limit, 2, object(), [best, move])
        return _compare_rounds(board, move, paired, {}, paired=True)

    best = discovery[max(discovery)][0]["pv"][0]
    abbreviated = ((shortened or discovery_limit.nodes < limit.nodes) and max(discovery) < limit.depth)
    if abbreviated and best == move and hint != move:
        # A low-cap result cannot overturn a different unrestricted preview
        # alternative without a full current-root search.
        checked = _completed_rounds(engine, board, limit, 1, object())
        return compare(checked) if checked else None
    result = compare(discovery)
    if (not abbreviated or best == move or
            (result is not None and result.quality.tier not in (MoveTier.T2, MoveTier.T3)
             and _corroborated_comparison(result))):
        return result
    # The full paired comparison may invalidate a shortened discovery. Reuse
    # it only if an independent maximum-cap discovery confirms its root.
    checked = _completed_rounds(engine, board, limit, 1, object())
    if not checked:
        return None
    if result is not None and checked[max(checked)][0]["pv"][0] == best:
        return result
    return compare(checked)


def _severe_pair(
    engine: ReviewEngine, board: chess.Board, move: chess.Move, alternative: chess.Move,
    limit: chess.engine.Limit, minimum_depth: int,
) -> tuple[_RootEvaluation | None, bool]:
    def confirmed(rounds: dict[int, _InfoRound]) -> bool:
        lines = rounds[max(rounds)]
        actual = next((line for line in lines if line["pv"][0] == move), None)
        quality = _assess_info(lines[0], actual, board.turn) if actual is not None else None
        return (quality is not None and quality.tier == MoveTier.T6
                and _confident_pair(rounds, board, move, minimum_depth, 3))

    rounds = _completed_rounds(engine, board, limit, 2, object(), [alternative, move], stop_when=confirmed)
    result = _compare_rounds(board, move, rounds, {}, paired=True)
    return result, result is not None and confirmed(rounds)


def _wdl_saturated(expected: float, margin: float = 0.025) -> bool:
    return expected <= margin or expected >= 1 - margin


def _leading_cp_gap(lines: list[EngineLine]) -> int | None:
    if len(lines) < 2:
        return None
    best, second = lines[0].score.score(), lines[1].score.score()
    return best - second if best is not None and second is not None else None


def _requires_independent_review(result: _RootEvaluation) -> bool:
    return (result.quality is None
            or not _wdl_saturated(result.lines[0].expected_score, 0.005)
            or not _wdl_saturated(result.played.expected_score, 0.005)
            or ((result.lines[0].score.score() is None) != (result.played.score.score() is None)))


def _saturated_preview_tie(seed: _RootEvaluation) -> bool:
    gap = _leading_cp_gap(seed.lines)
    return (seed.quality is not None and seed.quality.tier == MoveTier.T2
            and seed.played.rank == 1 and gap is not None and gap <= 20)


def _saturated_best_gate(
    board: chess.Board, move: chess.Move, depth: int,
    gap: int | None, neighbors: _PreviewNeighbors,
) -> Callable[[dict[int, _InfoRound]], bool]:
    """Confirm a stable, unrestricted played best that also led the preview.

    Adjacent previews corroborate the search; their scores are never used
    as the current root's evaluation or to rank a restricted pair.
    """
    previous, following = neighbors
    predicted = (previous is not None and previous.played is not None
                 and len(previous.played.pv) > 1 and previous.played.pv[1] == move)
    child = (following.top_moves[0] if predicted and following is not None
             and following.top_moves and (len(following.top_moves) > 1 or following.tier == MoveGrade.FORCED)
             else None)
    child_cp = child.score.score() if child is not None else None
    wide = gap is not None and (gap >= 80 or (gap >= 40 and predicted))
    window = 3 if gap is not None and gap >= 25 else 4
    minimum = depth + (2 if gap is not None and gap >= 40 else 3 if window == 3 else 5)
    color = board.turn

    def stable(rounds: dict[int, _InfoRound], latest: int, required: int,
               count: int, cp_span: int) -> tuple[int, float] | None:
        if latest < required:
            return None
        top = rounds[latest][0]
        if top["pv"][0] != move:
            return None
        cp = top["score"].pov(color).score()
        expected = top["wdl"].pov(color).expectation()
        if cp is None or not _wdl_saturated(expected):
            return None
        low = high = cp
        won = expected >= 0.975
        for d in range(latest - count + 1, latest):
            lines = rounds.get(d)
            if lines is None or lines[0]["pv"][0] != move:
                return None
            score = lines[0]["score"].pov(color).score()
            ep = lines[0]["wdl"].pov(color).expectation()
            if score is None or (ep < 0.975 if won else ep > 0.025):
                return None
            low, high = min(low, score), max(high, score)
        return (cp, expected) if high - low <= cp_span else None

    def confirmed(rounds: dict[int, _InfoRound]) -> bool:
        latest = max(rounds)
        if stable(rounds, latest, minimum, window, 40) is not None:
            return True
        # Six unchanged, completed best-move iterations corroborate a wider
        # score fluctuation without applying this shortcut to a non-leading move.
        if stable(rounds, latest, depth + 1, 6, 90) is not None:
            return True
        if child is not None and child_cp is not None:
            result = stable(rounds, latest, depth + 1, 3, 45)
            if (result is not None and abs(result[0] + child_cp) <= 35
                    and abs(result[1] + child.expected_score - 1) <= 0.012):
                return True
        return wide and stable(rounds, latest, depth + 1, 3, 40) is not None

    return confirmed


def _recent_pair_qualities(rounds: dict[int, _InfoRound], board: chess.Board,
                           move: chess.Move, window: int = 3) -> list[tuple[int, _Quality, chess.engine.InfoDict]]:
    recent = []
    for depth in sorted(rounds, reverse=True)[:window]:
        lines = rounds[depth]
        actual = next((line for line in lines if line["pv"][0] == move), None)
        quality = _assess_info(lines[0], actual, board.turn) if actual is not None else None
        if quality is None:
            return []
        recent.append((depth, quality, lines[0]))
    return recent

def _preview_reply(neighbors: _PreviewNeighbors) -> chess.Move | None:
    previous, _ = neighbors
    return previous.played.pv[1] if previous and previous.played and len(previous.played.pv) > 1 else None


def _adjacent_estimate(top: chess.engine.InfoDict, color: chess.Color,
                       neighbors: _PreviewNeighbors) -> _Quality | None:
    _, following = neighbors
    if following is None or not following.top_moves or (len(following.top_moves) < 2 and following.tier != MoveGrade.FORCED):
        return None
    child = following.top_moves[0]
    best, played = top["score"].pov(color), -child.score
    if best.score() is None or played.score() is None:
        return None
    expected, actual = top["wdl"].pov(color).expectation(), 1 - child.expected_score
    # This independent, shallow continuation is corroborating evidence only.
    # Every returned grade still comes from an exact pair at the current root.
    return _assess_scores(max(best, played), played, max(expected, actual), actual)


def _corroborated_mistake_gate(
    board: chess.Board, move: chess.Move, seed: _RootEvaluation,
    following: AnalyzedMove | None, depth: int,
) -> Callable[[dict[int, _InfoRound]], bool] | None:
    """Use an independent reply preview to confirm a wide-margin severe loss."""
    if (seed.quality.tier != MoveTier.T6 or seed.quality.expected_loss < 0.35
            or following is None or not following.top_moves
            or (len(following.top_moves) < 3 and following.tier != MoveGrade.FORCED)):
        return None
    alternative = seed.lines[0]
    child = following.top_moves[0]
    best_cp, child_cp = alternative.score.score(), child.score.score()
    if best_cp is None or child_cp is None:
        return None
    color = board.turn

    def confirmed(rounds: dict[int, _InfoRound]) -> bool:
        latest = max(rounds)
        if latest < depth + 2:
            return False
        recent = _recent_pair_qualities(rounds, board, move, 4)
        if (len(recent) != 4 or latest - recent[-1][0] != 3
                or any(q.tier != MoveTier.T6 or q.expected_loss < 0.35
                       or top["pv"][0].uci() != alternative.uci for _, q, top in recent)):
            return False
        losses = [q.expected_loss for _, q, _ in recent]
        if max(losses) - min(losses) > 0.05 or abs(losses[0] - seed.quality.expected_loss) > 0.12:
            return False
        top = recent[0][2]
        actual = next(line for line in rounds[latest] if line["pv"][0] == move)
        top_cp, actual_cp = top["score"].pov(color).score(), actual["score"].pov(color).score()
        return (top_cp is not None and actual_cp is not None
                and abs(top_cp - best_cp) <= 100
                and abs(top["wdl"].pov(color).expectation() - alternative.expected_score) <= 0.10
                and abs(actual_cp + child_cp) <= 65
                and abs(actual["wdl"].pov(color).expectation() + child.expected_score - 1) <= 0.035)

    return confirmed


def _cp_only_t3(quality: _Quality) -> bool:
    return (quality.tier == MoveTier.T3 and quality.expected_loss <= 0.01
            and quality.cp_loss is not None and 35 <= quality.cp_loss <= 100)


def _precision_interior(q: _Quality) -> bool:
    cp, raw, loss = q.cp_loss, q.expected_loss, q.quality_loss
    if q.tier not in (MoveTier.T3, MoveTier.T4, MoveTier.T5):
        return False
    if cp is not None and raw <= 0.01:
        if q.tier == MoveTier.T3:
            return 38 <= cp <= 100
        if q.tier == MoveTier.T4:
            return 145 <= cp <= 180
        return cp >= 235
    if q.tier == MoveTier.T3:
        return 0.015 <= loss <= 0.04
    if q.tier == MoveTier.T4:
        return 0.062 <= loss <= 0.088
    return 0.12 <= loss <= 0.21 and raw <= 0.21


def _globally_confirmed_pair(
    rounds: dict[int, _InfoRound], board: chess.Board, move: chess.Move,
    discovered: chess.engine.InfoDict, seed: _Quality | None,
) -> bool:
    """Keep a stable, interior grade when a separate unrestricted search agrees."""
    if discovered["depth"] < 14 or max(rounds) < 13:
        return False
    recent = _recent_pair_qualities(rounds, board, move)
    if len(recent) != 3 or recent[0][0] - recent[-1][0] != 2:
        return False
    depth, current, top = recent[0]
    if current.tier == MoveTier.T4 and depth < 15:
        return False
    # A shallower overall discovery needs independent preview agreement too.
    # In particular, a CP-only near-tie at the tier boundary may conceal a
    # deeper loss even when three pair iterations seem consistent.
    if discovered["depth"] < 20:
        if (seed is None or not _precision_interior(seed)
                or abs(seed.quality_loss - current.quality_loss) > 0.06
                or abs(seed.expected_loss - current.expected_loss) > 0.035
                or (seed.tier != current.tier and discovered["depth"] < 16)):
            return False
        if current.expected_loss <= 0.01 and (seed.cp_loss is None or current.cp_loss is None
                or abs(seed.cp_loss - current.cp_loss) > 90):
            return False
    alternative = discovered["pv"][0]
    if any(q.tier != current.tier or line["pv"][0] != alternative
           or not _precision_interior(q) for _, q, line in recent):
        return False
    cp, global_cp = top["score"].pov(board.turn).score(), discovered["score"].pov(board.turn).score()
    if (cp is None or global_cp is None or abs(cp - global_cp) > 25
            or abs(top["wdl"].pov(board.turn).expectation()
                   - discovered["wdl"].pov(board.turn).expectation()) > 0.035):
        return False
    raw = [q.expected_loss for _, q, _ in recent]
    if max(raw) - min(raw) > 0.025:
        return False
    if current.expected_loss <= 0.01:
        losses = [q.cp_loss for _, q, _ in recent]
        if any(value is None for value in losses) or max(losses) - min(losses) > 65:
            return False
    return True


def _independent_cp_t3(
    rounds: dict[int, _InfoRound], board: chess.Board, move: chess.Move,
    discovered: chess.engine.InfoDict, seed: _RootEvaluation,
) -> bool:
    """A globally discovered alternative and five stable T3 pair iterations."""
    if discovered["depth"] < 14 or max(rounds) < 14:
        return False
    alternative = discovered["pv"][0]
    recent = _recent_pair_qualities(rounds, board, move, 5)
    if (len(recent) != 5 or recent[0][0] - recent[-1][0] != 4
            or any(q.tier != MoveTier.T3 or line["pv"][0] != alternative for _, q, line in recent)):
        return False
    top = recent[0][2]
    expected = top["wdl"].pov(board.turn).expectation()
    if not _wdl_saturated(expected) or not all(_cp_only_t3(q) for _, q, _ in recent[:3]):
        return False
    losses = [q.cp_loss for _, q, _ in recent[:3]]
    raw = [q.expected_loss for _, q, _ in recent[:3]]
    if max(losses) - min(losses) > 65 or max(raw) - min(raw) > 0.035:
        return False
    cp, global_cp = top["score"].pov(board.turn).score(), discovered["score"].pov(board.turn).score()
    close = (cp is not None and global_cp is not None and abs(cp - global_cp) <= 90
             and abs(expected - discovered["wdl"].pov(board.turn).expectation()) <= 0.05)
    return (close or seed.quality is not None and seed.quality.tier == MoveTier.T3
            and abs(seed.quality.expected_loss - raw[0]) <= 0.035)


def _saturated_t3_gate(
    board: chess.Board, move: chess.Move, seed: _RootEvaluation,
    neighbors: _PreviewNeighbors, *, global_confirmed: bool,
) -> Callable[[dict[int, _InfoRound]], bool]:
    alternative = chess.Move.from_uci(seed.lines[0].uci)
    predicted = _preview_reply(neighbors) == alternative

    def confirmed(rounds: dict[int, _InfoRound]) -> bool:
        recent = _recent_pair_qualities(rounds, board, move)
        if len(recent) != 3 or recent[0][0] - recent[-1][0] != 2:
            return False
        depth, current, top = recent[0]
        if (not _wdl_saturated(top["wdl"].pov(board.turn).expectation())
                or any(line["pv"][0] != alternative or not _cp_only_t3(q) for _, q, line in recent)):
            return False
        losses = [q.cp_loss for _, q, _ in recent]
        raw = [q.expected_loss for _, q, _ in recent]
        proxy = _adjacent_estimate(top, board.turn, neighbors)
        corroborated = (proxy is not None and proxy.tier == MoveTier.T3 and proxy.cp_loss is not None
                        and abs(proxy.cp_loss - current.cp_loss) <= 60
                        and abs(proxy.expected_loss - current.expected_loss) <= 0.04)
        preview_same = (seed.quality.tier == MoveTier.T3
                        and abs(seed.quality.expected_loss - current.expected_loss) <= 0.035)
        if max(losses) - min(losses) <= 40 and max(raw) - min(raw) <= 0.035:
            if seed.quality.tier == MoveTier.T2:
                if depth >= 13 and predicted and corroborated and _cp_only_t3(proxy):
                    return True
            elif depth >= 15 and global_confirmed and preview_same and corroborated:
                return True
        if depth < 16 or max(raw) - min(raw) > 0.0175:
            return False
        long = _recent_pair_qualities(rounds, board, move, 6)
        return (len(long) == 6 and depth - long[-1][0] == 5
                and all(q.tier == MoveTier.T3 and line["pv"][0] == alternative
                        for _, q, line in long)
                and (global_confirmed or corroborated))

    return confirmed



def _inside_cp_tier(quality: _Quality) -> bool:
    cp = quality.cp_loss
    if cp is None:
        return False
    if quality.tier == MoveTier.T2:
        return cp <= 8
    if quality.tier == MoveTier.T3:
        return 37 <= cp <= 100
    if quality.tier == MoveTier.T4:
        return 146 <= cp <= 179
    return quality.tier == MoveTier.T5 and cp >= 225


def _stable_pair_quality(recent: list[tuple[int, _Quality, chess.engine.InfoDict]],
                         seed: _Quality, minimum_depth: int) -> bool:
    if len(recent) < 3 or recent[0][0] < minimum_depth or recent[0][0] - recent[-1][0] > 3:
        return False
    depth, current, _ = recent[0]
    qualities = [quality for _, quality, _ in recent]
    low, high = min(q.expected_loss for q in qualities), max(q.expected_loss for q in qualities)
    if any(q.tier != current.tier for q in qualities) or high - low > 0.06:
        return False
    if current.tier == MoveTier.T6:
        large_loss = seed.tier == current.tier and min(seed.expected_loss, low) >= 0.6
        # Medium severe losses can stay flat through depth 16 before a
        # tactical defense is found. Require the deeper completed window.
        return large_loss or (depth >= minimum_depth + 5 and low >= 0.35)
    if all(q.expected_loss <= 0.01 and _inside_cp_tier(q) for q in qualities):
        if current.tier == MoveTier.T2:
            return depth >= minimum_depth + 2
        losses = [q.cp_loss for q in qualities]
        return (current.tier == MoveTier.T5 and min(losses) >= 425) or max(losses) - min(losses) <= 40
    return all(_comfortable_quality(q) for q in qualities)


def _quick_near_root(
    engine: ReviewEngine, board: chess.Board, move: chess.Move,
    seed: _RootEvaluation, limit: chess.engine.Limit, full: chess.engine.Limit,
    *, early_best: Callable[[dict[int, _InfoRound]], bool] | None = None,
) -> _RootEvaluation | None:
    """One unrestricted discovery for likely best moves, followed by at most one pair."""
    quality = seed.quality
    depth = limit.depth
    decisive = _decisive_near_best(seed)
    token = object()

    def actual_confirmed(rounds: dict[int, _InfoRound]) -> bool:
        top = rounds[max(rounds)][0]
        if top["pv"][0] != move:
            return False
        if early_best is not None and early_best(rounds):
            return True
        saturated = _wdl_saturated(top["wdl"].pov(board.turn).expectation(), 0.02)
        return _stable_best(rounds, depth + (4 if saturated else 2), 3)

    discovery = _completed_rounds(
        engine, board, chess.engine.Limit(depth=min(full.depth, depth + (5 if decisive else 4)),
                                         nodes=min(full.nodes, 240_000 if decisive else 150_000)),
        1, token, stop_when=actual_confirmed,
    )
    if not discovery:
        return None
    top = discovery[max(discovery)][0]
    best = top["pv"][0]
    if best == move:
        return _compare_rounds(board, move, discovery, {})

    # The discovery can stop early only when the actual move is the best.
    # Reaching this branch means its UCI search finished naturally; the
    # subsequent pair can safely retain that deterministic same-root hash.
    saturated = _wdl_saturated(top["wdl"].pov(board.turn).expectation(), 0.02)

    def confirmed(rounds: dict[int, _InfoRound]) -> bool:
        recent = _recent_pair_qualities(rounds, board, move)
        if not recent:
            return False
        _, current, first = recent[0]
        same = (current.tier == quality.tier and best.uci() == seed.lines[0].uci
                and abs(current.expected_loss - quality.expected_loss) <= 0.035)
        if (current.tier in (MoveTier.T2, MoveTier.T3) and current.expected_loss <= 0.04
                and _wdl_saturated(first["wdl"].pov(board.turn).expectation(), 0.02)):
            required = depth + 4
        elif current.tier == MoveTier.T6 or 0.16 <= current.expected_loss <= 0.32:
            required = depth + (3 if same and current.expected_loss >= 0.55 else 5)
        elif current.tier == MoveTier.T2 or (current.tier == MoveTier.T3 and current.expected_loss <= 0.01):
            required = depth + 3
        else:
            required = depth + (1 if same else 3)
        return _confident_pair(rounds, board, move, min(required, full.depth), 3)

    pairs = _completed_rounds(engine, board, chess.engine.Limit(depth=full.depth,
                              nodes=min(full.nodes, 350_000 if saturated else 220_000)),
                              2, token, [best, move], stop_when=confirmed)
    return _compare_rounds(board, move, pairs, {}, paired=True)


def _adaptive_pair(
    engine: ReviewEngine, board: chess.Board, move: chess.Move, best: chess.Move,
    seed: _Quality, limit: chess.engine.Limit, full: chess.engine.Limit,
    *, discovered: chess.engine.InfoDict | None = None,
    early_severe: Callable[[dict[int, _InfoRound]], bool] | None = None,
) -> tuple[_RootEvaluation | None, bool]:
    """Search a decisive candidate pair within the independent precision budget."""
    depth = limit.depth
    critical = seed.tier == MoveTier.T4 or seed.expected_loss >= 0.16

    def confirmed(rounds: dict[int, _InfoRound]) -> bool:
        if discovered is not None and _globally_confirmed_pair(rounds, board, move, discovered, seed):
            return True
        recent = _recent_pair_qualities(rounds, board, move)
        if len(recent) < 3:
            return False
        _, current, _ = recent[0]
        if current.tier == MoveTier.T6:
            return (_stable_pair_quality(recent, seed, depth + 1)
                    or (early_severe is not None and early_severe(rounds)))
        if current.tier == MoveTier.T2:
            return False
        if current.expected_loss <= 0.01 and current.cp_loss is not None:
            if current.tier == MoveTier.T5 and current.cp_loss >= 425:
                return _stable_pair_quality(recent, seed, depth)
            return _inside_cp_tier(current) and _stable_pair_quality(recent, seed, depth + 4)
        # A T4 or a loss close to the severe boundary can conceal a tactical
        # horizon. Don't finish its ordinary pair at a seemingly stable T4/T5.
        if critical and (seed.tier == MoveTier.T4 or current.expected_loss >= 0.16):
            return False
        same = seed.tier == current.tier and abs(seed.expected_loss - current.expected_loss) <= 0.025
        return _stable_pair_quality(recent, seed, depth + (1 if same else 3))

    pairs = _completed_rounds(engine, board, full, 2, object(), [best, move], stop_when=confirmed)
    return _compare_rounds(board, move, pairs, {}, paired=True), bool(pairs and confirmed(pairs))


def _saturated_near_root(
    engine: ReviewEngine, board: chess.Board, move: chess.Move,
    seed: _RootEvaluation, limit: chess.engine.Limit, neighbors: _PreviewNeighbors,
) -> _RootEvaluation | None:
    """Shorten discovery only for a corroborated alternative, never a cheap played best."""
    alternative = chess.Move.from_uci(seed.lines[0].uci)
    predicted = _preview_reply(neighbors) == alternative
    stopped_early = False

    def confirmed_alternative(rounds: dict[int, _InfoRound]) -> bool:
        nonlocal stopped_early
        depth = max(rounds)
        if alternative == move or depth < 16:
            return False
        recent = [rounds.get(d) for d in range(depth - 3, depth + 1)]
        if any(not lines or lines[0]["pv"][0] != alternative for lines in recent):
            return False
        top = recent[-1][0]
        estimate = _adjacent_estimate(top, board.turn, neighbors)
        if depth < 18 and not (predicted or estimate is not None and estimate.tier != MoveTier.T2):
            return False
        cp = [lines[0]["score"].pov(board.turn).score() for lines in recent]
        expected = [lines[0]["wdl"].pov(board.turn).expectation() for lines in recent]
        if any(value is None for value in cp) or max(cp) - min(cp) > 65 or max(expected) - min(expected) > 0.02:
            return False
        stopped_early = True
        return True

    def compare(best: chess.Move, global_confirmed: bool) -> _RootEvaluation | None:
        gate = _saturated_t3_gate(board, move, seed, neighbors, global_confirmed=global_confirmed)
        pairs = _completed_rounds(
            engine, board, limit, 2, object(), [best, move],
            stop_when=lambda rounds: gate(rounds) or (
                global_confirmed and _independent_cp_t3(rounds, board, move, discovery[max(discovery)][0], seed)),
        )
        return _compare_rounds(board, move, pairs, {}, paired=True)

    discovery = _completed_rounds(engine, board, limit, 1, object(), stop_when=confirmed_alternative)
    if not discovery:
        return None
    best = discovery[max(discovery)][0]["pv"][0]
    if best == move:
        return _compare_rounds(board, move, discovery, {})
    result = compare(best, not stopped_early)
    if not stopped_early or result is not None and result.quality.tier == MoveTier.T3:
        return result
    # A near tie or another grade after a shortened discovery is not enough
    # to rule out a better legal move. Restore the independent full search.
    discovery = _completed_rounds(engine, board, limit, 1, object())
    if not discovery:
        return None
    checked = discovery[max(discovery)][0]["pv"][0]
    if checked == move:
        return _compare_rounds(board, move, discovery, {})
    return result if checked == best and result is not None else compare(checked, True)


def _review_nonbest(
    engine: ReviewEngine, board: chess.Board, move: chess.Move, best: chess.Move,
    seed: _RootEvaluation, limit: chess.engine.Limit, full: chess.engine.Limit,
    neighbors: _PreviewNeighbors,
) -> _RootEvaluation | None:
    quality = seed.quality
    if quality.tier == MoveTier.T4 and seed.played.rank == 0:
        # A played root missing from the shallow candidates is an unreliable
        # starting pair. Discover the best before committing the full pair budget.
        discovery = _completed_rounds(engine, board, full, 1, object())
        if not discovery:
            return None
        other = discovery[max(discovery)][0]["pv"][0]
        if other == move:
            return _compare_rounds(board, move, discovery, {})
        compared, _ = _adaptive_pair(engine, board, move, other, quality, limit, full,
                                      discovered=discovery[max(discovery)][0])
        return compared
    early_severe = _corroborated_mistake_gate(board, move, seed, neighbors[1], limit.depth)
    result, stable = _adaptive_pair(engine, board, move, best, quality, limit, full,
                                    early_severe=early_severe)
    if result is None:
        return None
    current = result.quality
    if current.tier == MoveTier.T6 and (stable or _clear_mistake_agreement(result, seed, limit.depth + 1)):
        return result
    if current.tier == MoveTier.T5 and current.expected_loss <= 0.01 and (current.cp_loss or 0) >= 425:
        return result
    if (current.tier in (MoveTier.T3, MoveTier.T4, MoveTier.T5) and current.expected_loss >= 0.02
            and current.tier == quality.tier and (stable or _comfortable_quality(current))):
        return result
    if (current.tier in (MoveTier.T4, MoveTier.T5)
            and current.expected_loss <= 0.01 and _inside_cp_tier(current) and stable):
        return result
    if quality.tier == MoveTier.T4 and current.tier == quality.tier:
        return result

    # A restricted near tie or changed judgment still needs an unrestricted
    # best. If it confirms the already searched alternative, reuse the pair.
    def confirmed(rounds: dict[int, _InfoRound]) -> bool:
        return ((quality.tier != MoveTier.T4 and _stable_best(rounds, limit.depth + 4, 3))
                or (_corroborated_comparison(result) and _stable_alternative(rounds, board, best)))

    discovery = _completed_rounds(engine, board, full, 1, object(), stop_when=confirmed)
    if discovery:
        other = discovery[max(discovery)][0]["pv"][0]
        if other == move:
            verified = _compare_rounds(board, move, discovery, {})
        elif other == best:
            return result
        else:
            verified, _ = _adaptive_pair(engine, board, move, other, quality, limit, full)
        if verified is not None:
            return verified
    return replace(result, quality=None, uncertainty="refinement_inconclusive")


def _default_review_root(
    engine: ReviewEngine, board: chess.Board, move: chess.Move,
    seed: _RootEvaluation, limit: chess.engine.Limit, max_nodes: int,
    neighbors: _PreviewNeighbors,
) -> tuple[_RootEvaluation, bool] | None:
    """Choose a fast precision route only for a strongly saturated preview."""
    quality = seed.quality
    depth = limit.depth
    full = _precision_limit(depth, max_nodes)
    gap = _leading_cp_gap(seed.lines)
    if quality.tier == MoveTier.T2:
        if seed.played.rank != 1:
            result = _saturated_near_root(engine, board, move, seed, full, neighbors)
        else:
            early_best = _saturated_best_gate(board, move, depth, gap, neighbors)
            if gap is not None and gap >= 80:
                result = _quick_near_root(engine, board, move, seed, limit, full, early_best=early_best)
                if result is not None and result.quality.tier == MoveTier.T2 and result.played.rank == 1:
                    return result, result.played.depth > depth
                return None
            result = _precision_root(engine, board, move, full, depth + 6, verify_best_depth=depth + 6,
                                     early_best=early_best, preview_seed=seed)
        return (result, True) if result is not None else None

    if (quality.tier == MoveTier.T3 and quality.expected_loss <= 0.005
            and quality.cp_loss is not None and not 35 <= quality.cp_loss <= 95):
        # A CP-only boundary cannot pass the shallow agreement gate. Avoid
        # starting the base pair only to discard it for independent discovery.
        required = depth + (6 if seed.played.rank == 0 else 4)
        budget = full if seed.played.rank == 0 else chess.engine.Limit(depth=full.depth, nodes=min(full.nodes, 900_000))
        result = _precision_root(engine, board, move, budget, required, verify_best_depth=required,
                                 early_pair=_saturated_t3_gate(board, move, seed, neighbors, global_confirmed=True),
                                 preview_seed=seed)
        if result is not None and result.quality.expected_loss < 0.16:
            return result, True

    best = chess.Move.from_uci(seed.lines[0].uci)
    if best != move and quality.tier in (MoveTier.T4, MoveTier.T5, MoveTier.T6):
        result = _review_nonbest(engine, board, move, best, seed, limit, full, neighbors)
        if result is not None:
            return result, True
    return None


def _review_root(
    engine: ReviewEngine, board: chess.Board, move: chess.Move,
    limit: chess.engine.Limit, legal_count: int, game_token: object | None,
    max_nodes: int, preview: AnalyzedMove | None,
    neighbors: _PreviewNeighbors,
) -> tuple[_RootEvaluation, bool]:
    seed = _preview_root(engine, board, move, legal_count, max_nodes, game_token, preview)
    # Mate on this move is already an exact terminal result; there is no
    # stronger alternative for a deeper search to discover.
    if (seed.quality is not None and seed.quality.tier == MoveTier.T2
            and seed.played.score.mate() == 1):
        return seed, False
    if limit.depth != DEFAULT_REVIEW_DEPTH:
        return _seeded_review_root(engine, board, move, limit, game_token, max_nodes, seed, neighbors)
    if _requires_independent_review(seed) or _saturated_preview_tie(seed):
        available = seed
    else:
        available, refined = _seeded_review_root(engine, board, move, limit, game_token, max_nodes, seed, neighbors)
        if not _requires_independent_review(available):
            return available, refined
    verified = _independent_review_root(engine, board, move, _precision_limit(limit.depth, max_nodes), seed)
    if verified is not None:
        return verified, True
    return replace(available, quality=None, uncertainty="refinement_inconclusive"), True


def _seeded_review_root(
    engine: ReviewEngine, board: chess.Board, move: chess.Move,
    limit: chess.engine.Limit, game_token: object | None, max_nodes: int,
    seed: _RootEvaluation, neighbors: _PreviewNeighbors,
) -> tuple[_RootEvaluation, bool]:
    if limit.depth == DEFAULT_REVIEW_DEPTH and seed.quality is not None:
        result = _default_review_root(engine, board, move, seed, limit, max_nodes, neighbors)
        if result is not None:
            return result
    # Skip a shallow query when the preview already exposes a decisive
    # near-best position that requires independent global discovery.
    saturation_risk = _decisive_near_best(seed) and seed.quality.tier == MoveTier.T2
    first = None if saturation_risk else _guided_root(engine, board, move, limit, game_token, seed)
    if _decisive_near_best(first):
        x, y = first.quality, seed.quality
        saturation_risk = (x.tier == MoveTier.T2 or y is None or y.tier != MoveTier.T3
                           or min(x.expected_loss, y.expected_loss) <= 0.02
                           or min(x.cp_loss or 0, y.cp_loss or 0) <= 20)
    if (not saturation_risk and first is not None and first.played is not None
            and first.played.depth >= limit.depth):
        if (_preview_agreement(first, seed)
                or (first.played.depth >= limit.depth + 2 and _saturated_agreement(first, seed))
                or _clear_mistake_agreement(first, seed, limit.depth + 1)
                or _capped_cp_agreement(first, seed)):
            return first, False

    # Select one independent refinement budget instead of repeating a medium
    # search and its overlapping deeper iterations.
    serious_risk = any(
        result is not None and result.quality is not None and result.quality.expected_loss >= 0.16
        for result in (seed, first)
    )

    strict = serious_risk or saturation_risk or any(
        result is not None and result.quality is not None and
        (result.quality.tier == MoveTier.T2
         or (result.quality.tier == MoveTier.T3 and result.quality.expected_loss <= 0.01))
        for result in (seed, first)
    )
    grade_disagreement = (first is not None and first.quality is not None and seed.quality is not None
                          and abs(int(first.quality.tier.value[1:]) - int(seed.quality.tier.value[1:])) >= 2)
    undiscovered_alternative = (_decisive_near_best(seed) and seed.quality.tier == MoveTier.T3
                                and seed.played.rank == 0)
    full_limit = _precision_limit(limit.depth, max_nodes)
    deep_limit = full_limit
    hint = None
    consistent_severe = (
        first is not None and first.quality is not None and first.previous is not None
        and seed.quality is not None
        and first.quality.tier == first.previous.tier == seed.quality.tier == MoveTier.T6
        and abs(first.quality.expected_loss - first.previous.expected_loss) <= 0.06
        and abs(first.quality.expected_loss - seed.quality.expected_loss) <= 0.08
    )
    if consistent_severe:
        # One sufficiently better legal alternative proves a severe mistake.
        # Rediscover globally only if the direct high-precision pair fails
        # to confirm it; an unchanged alternative can reuse that exact pair.
        alternative = next((chess.Move.from_uci(result.lines[0].uci)
                            for result in (first, seed)
                            if result is not None and result.lines and result.lines[0].uci != move.uci()), None)
        if alternative is not None:
            compared, confirmed = _severe_pair(engine, board, move, alternative, deep_limit, limit.depth + 4)
            if confirmed:
                return compared, True
            if compared is not None:
                hint = (alternative, compared)
    elif (not serious_risk and not saturation_risk and not undiscovered_alternative
          and not grade_disagreement and limit.depth == DEFAULT_REVIEW_DEPTH):
        # Near ties and saturated CP boundaries need more evidence than
        # ordinary grade disagreements, but not the severe-move maximum.
        deep_limit = chess.engine.Limit(depth=deep_limit.depth,
                                        nodes=min(deep_limit.nodes, 900_000 if strict else 450_000))
    extra_depth = (6 if undiscovered_alternative or (saturation_risk and grade_disagreement)
                   else 4 if strict or grade_disagreement else 2)
    minimum_depth = min(full_limit.depth, limit.depth + extra_depth)
    early_pair = None
    if (limit.depth == DEFAULT_REVIEW_DEPTH and seed.quality is not None
            and seed.quality.tier == MoveTier.T3 and _wdl_saturated(seed.lines[0].expected_score)):
        early_pair = _saturated_t3_gate(board, move, seed, neighbors, global_confirmed=True)
    deep = _precision_root(engine, board, move, deep_limit, minimum_depth,
                           verify_best_depth=max(minimum_depth, limit.depth + 4), paired_hint=hint,
                           early_pair=early_pair,
                           preview_seed=seed if limit.depth == DEFAULT_REVIEW_DEPTH else None)
    if (not serious_risk and deep is not None and deep.quality is not None
            and deep.quality.expected_loss >= 0.16 and deep_limit.nodes < full_limit.nodes):
        deep = _precision_root(engine, board, move, full_limit, limit.depth + 4)
    if deep is not None and deep.quality is not None:
        return deep, True
    # Do not silently present an unconfirmed shallow grade if a required
    # precision search fails to produce a comparable pair.
    available = (hint[1] if hint is not None else None) or first or seed
    return replace(available, quality=None, uncertainty="refinement_inconclusive"), True


def _needs_swing_confirmation(evaluation: _RootEvaluation) -> bool:
    """Reserve extra depth for plausible win-loss flips and marginal defenses."""
    q = evaluation.quality
    if q is None or q.cp_loss is None or q.cp_loss < 150:
        return False
    best, played = evaluation.lines[0], evaluation.played
    if (0.30 <= best.expected_score <= 0.65 and played.expected_score <= 0.05
            and played.score.score() <= -200):
        # A marginal defense and a winning reply can change with depth.
        return True
    return (q.cp_loss >= 220 and q.expected_loss >= 0.55 and best.expected_score >= 0.90
            and played.expected_score <= 0.45 and best.score.score() >= 125 and played.score.score() <= -50
            and _decision_grade(best.score, played.score, best.expected_score, q) != MoveGrade.BLUNDER)


def _verify_tactical_choice(
    engine: ReviewEngine, board: chess.Board, move: chess.Move, evaluation: _RootEvaluation,
    preview: AnalyzedMove | None, limit: chess.engine.Limit, max_nodes: int,
) -> tuple[_RootEvaluation, bool]:
    """Replace a single PV or a restricted pair only with a completed global comparison."""
    played, quality = evaluation.played, evaluation.quality
    if (quality is None or quality.tier != MoveTier.T2 or played.score.mate() == 1
            or (not evaluation.restricted and len(evaluation.lines) >= 2)):
        return evaluation, False

    offered = played.expected_score >= 0.45 and _piece_offer(board, played.pv) is not None
    unique = preview is not None and preview.is_only_best
    quiet = (not offered and played.rank == 1 and played.expected_score >= 0.45
             and (unique or (board.occupied == board.pawns | board.kings and played.expected_score >= 0.90))
             and _quiet_tactic(board, played) is not None)
    if not offered and not quiet and not (unique and played.rank == 1 and not evaluation.restricted):
        return evaluation, False

    budget = _precision_limit(limit.depth, max_nodes) if offered or quiet else limit
    rounds = _completed_rounds(engine, board, budget, 2, object())
    # Do not fall back to an earlier iteration in which the move happened
    # to be in the top two, or present an incomplete comparison as proof.
    if not rounds or max(rounds) < min(limit.depth, 14):
        return evaluation, True
    latest = rounds[max(rounds)]
    if all(info["pv"][0] != move for info in latest):
        return evaluation, True
    compared = _compare_rounds(board, move, rounds, {})
    if compared is None or len(compared.lines) != 2:
        return evaluation, True
    if compared.quality.tier != MoveTier.T2 and compared.played.depth < played.depth:
        return evaluation, True
    return compared, True


def _analyze_move(
    engine: ReviewEngine,
    board: chess.Board,
    move: chess.Move,
    halfmove: int,
    limit: chess.engine.Limit,
    book: bool,
    game_token: object | None = None,
    refinement_max_nodes: int | None = None,
    preview: AnalyzedMove | None = None,
    preview_neighbors: _PreviewNeighbors = (None, None),
) -> AnalyzedMove:
    color = "white" if board.turn == chess.WHITE else "black"
    fen_before = board.fen()
    move_number = board.fullmove_number
    san, uci = board.san(move), move.uci()
    legal_count = board.legal_moves.count()
    if refinement_max_nodes is not None and not book and legal_count > 1:
        evaluation, refined = _review_root(engine, board, move, limit, legal_count, game_token,
                                           refinement_max_nodes, preview, preview_neighbors)
        if (limit.depth == DEFAULT_REVIEW_DEPTH and refinement_max_nodes > PRECISION_NODES[DEFAULT_REVIEW_DEPTH]
                and _needs_swing_confirmation(evaluation)):
            refined = True
            checked = _independent_review_root(
                engine, board, move, chess.engine.Limit(depth=26, nodes=min(refinement_max_nodes, PRECISION_NODES[18])),
                evaluation,
            )
            if checked is not None and checked.quality is not None and checked.played.depth >= evaluation.played.depth:
                evaluation = checked
        evaluation, compared = _verify_tactical_choice(
            engine, board, move, evaluation, preview, limit, refinement_max_nodes,
        )
        refined = refined or compared
    else:
        candidate_count = 3 if limit.depth == PREVIEW_DEPTH else 2
        evaluation = _search_root(engine, board, move, limit, legal_count, game_token, candidate_count)
        refined = False

    lines, played, quality = evaluation.lines, evaluation.played, evaluation.quality
    tier = None
    only_best = False
    sacrifice = 0
    if quality is not None:
        best = lines[0]
        second = lines[1] if not evaluation.restricted and len(lines) > 1 and lines[1].rank == 2 else None
        only_best = bool(played.rank == 1 and second is not None
                         and best.expected_score - second.expected_score >= 0.12)
        if legal_count == 1:
            tier = MoveGrade.FORCED
        elif book:
            tier = MoveGrade.BOOK
        else:
            tier = _move_grade(board, best, played, quality)
            if (tier == MoveGrade.BEST and played.expected_score >= 0.45 and second is not None
                    and played.rank in (1, 2) and played.depth == second.depth == best.depth):
                offer = _piece_offer(board, played.pv)
                sacrifice = offer.investment if offer else 0
                if sacrifice:
                    alternative = second if played.rank == 1 else best
                    if _is_brilliant(board, played, alternative, sacrifice):
                        tier = MoveGrade.BRILLIANT
                elif played.rank == 1 and _is_great(board, best, second, offer):
                    tier = MoveGrade.GREAT

    board.push(move)
    return AnalyzedMove(
        halfmove=halfmove, move_number=move_number, color=color, san=san, uci=uci,
        fen_before=fen_before, fen_after=board.fen(), top_moves=lines, played=played,
        tier=tier, expected_score_loss=quality.expected_loss if quality else None,
        quality_loss=quality.quality_loss if quality else None, cp_loss=quality.cp_loss if quality else None,
        is_only_best=only_best, sacrifice_value=sacrifice, uncertainty=evaluation.uncertainty, refined=refined,
    )


def _grade_reply(move: AnalyzedMove, previous: AnalyzedMove, board: chess.Board) -> AnalyzedMove:
    """Recognize a chance created by the immediately preceding opponent error."""
    if previous.tier not in (MoveGrade.MISTAKE, MoveGrade.MISS, MoveGrade.BLUNDER):
        return move
    if move.tier == MoveGrade.MISTAKE:
        other = move.played
    elif move.tier == MoveGrade.BEST and move.is_only_best and not move.sacrifice_value:
        other = move.top_moves[1]
    else:
        return move  # In particular, never hide a new blunder behind a miss.

    # Flip the opponent's WDL to the mover's perspective. Both independent
    # roots must agree that a win or a saving defense appeared and was at stake.
    best = move.top_moves[0]
    available = min(best.expected_score, round(1 - previous.played.expected_score, 4))
    fallback = max(other.expected_score, round(1 - previous.top_moves[0].expected_score, 4))
    if not _changes_outcome(available, fallback):
        return move
    if move.tier == MoveGrade.MISTAKE:
        return replace(move, tier=MoveGrade.MISS)

    # Credit a unique forcing check that both searches foresaw, not a free
    # capture, a mate in one or a restricted engine pair.
    reply = best.pv[0]
    if (len(previous.played.pv) > 1 and previous.played.pv[1] == reply and len(best.pv) >= 3
            and _has_score_margin(best, other, 150) and not board.is_capture(reply) and board.gives_check(reply)):
        return replace(move, tier=MoveGrade.GREAT)
    return move


def _credit_discovery(move: AnalyzedMove, recent: dict[str, AnalyzedMove],
                      moves: list[chess.Move], board: chess.Board) -> AnalyzedMove:
    """Credit a short, exactly predicted tactical sequence at its discovery."""
    if move.tier not in (MoveGrade.BRILLIANT, MoveGrade.GREAT):
        return move
    # A new sacrifice is a separate decision, even in a predicted combination.
    origin = recent.get(move.color) if move.tier == MoveGrade.GREAT else None
    if origin is not None and origin.played is not None:
        offset = move.halfmove - origin.halfmove
        if (offset in (2, 4) and len(origin.played.pv) > offset
                and origin.played.pv[:offset + 1] == tuple(moves[origin.halfmove:move.halfmove + 1])
                and _quiet_tactic(board, move.played) not in ("tempo", "net")):
            return replace(move, tier=MoveGrade.BEST)
    recent[move.color] = move
    return move


def _opening_info(game: chess.pgn.Game) -> dict:
    eco = game.headers.get("ECO")
    name = game.headers.get("Opening")
    variation = game.headers.get("Variation")
    if name and variation:
        name = f"{name}: {variation}"
    board = game.board()
    th_plies = 0
    last_entry = None
    if opening_db.is_loaded() and board.fen() == chess.Board().fen():
        for move in game.mainline_moves():
            board.push(move)
            entry = opening_db.get_entry_by_epd(" ".join(board.fen().split()[:4]))
            if not entry:
                break
            th_plies += 1
            last_entry = entry
    if last_entry:
        eco = eco or last_entry.get("eco")
        name = name or (opening_db.get_name_by_eco(eco) if eco else None) or last_entry.get("name")
    return {key: value for key, value in {"eco": eco, "name": name,
            "th_plies": th_plies, "th_fullmoves": (th_plies + 1) // 2}.items() if value}


def _refinement_priority(preview: AnalyzedMove) -> tuple[int, int]:
    """Dispatch expensive search routes first; publish results in PGN order."""
    quality = _preview_quality(preview)
    tier = quality.tier if quality else None
    if tier is None or tier == MoveTier.T4:
        cost = 10
    else:
        saturated = _wdl_saturated(preview.top_moves[0].expected_score)
        loss = preview.expected_score_loss or 0
        if tier == MoveTier.T2:
            gap = _leading_cp_gap(preview.top_moves)
            if saturated:
                cost = 12 if preview.played.rank != 1 else 6 if gap is None or gap < 80 else 2
            else:
                cost = 1 if preview.played.rank == 1 else 3
        elif tier == MoveTier.T3:
            cost = 9 if saturated else 3
        elif tier == MoveTier.T5:
            cost = 6 if saturated or loss >= 0.16 else 4
        else:
            cost = 5 if loss < 0.6 else 2
    # A shallow completed preview under the same node cap suggests a costly root.
    return cost, -(preview.played.depth if preview.played else 0)


def _preview_quality(preview: AnalyzedMove) -> _Quality | None:
    if preview.tier is None or preview.played is None or not preview.top_moves:
        return None
    best = preview.top_moves[0]
    return _assess_scores(best.score, preview.played.score, best.expected_score, preview.played.expected_score)


def _uses_review_neighbors(preview: AnalyzedMove) -> bool:
    quality = _preview_quality(preview)
    if quality is None:
        return False
    return ((quality.tier == MoveTier.T6 and quality.expected_loss >= 0.35)
            or (quality.tier in (MoveTier.T2, MoveTier.T3)
                and _wdl_saturated(preview.top_moves[0].expected_score)))


class _ReviewReader(chess.pgn.GameBuilder):
    def handle_error(self, error: Exception) -> None:
        # The default builder logs the player's position and returns a partial game.
        raise ValueError("Invalid PGN") from error


def analyze_game_streaming(
    pgn_str: str,
    game_id: str = "",
    stockfish_depth: int = DEFAULT_REVIEW_DEPTH,
    on_init: Callable[[dict], None] | None = None,
    on_phase: Callable[[ReviewPhase, int], None] | None = None,
    on_move: Callable[[dict], None] | None = None,
    on_preview: Callable[[BothPlayersAnalysisResult], None] | None = None,
    cancel_event: threading.Event | None = None,
    engine_pool: ReviewEnginePool | None = None,
) -> BothPlayersAnalysisResult | None:
    if stockfish_depth not in REVIEW_DEPTHS:
        raise ValueError("Unsupported review depth")
    if not pgn_str.strip() or len(pgn_str) > MAX_PGN_LENGTH:
        raise ValueError("Invalid PGN length")
    validate_pgn_structure(pgn_str)
    stream = io.StringIO(pgn_str)
    game = chess.pgn.read_game(stream, Visitor=_ReviewReader)
    if game is None or stream.read().strip():
        raise ValueError("Expected a single PGN game")
    starting_board = game.board()
    if starting_board.uci_variant != "chess" or starting_board.chess960 or not starting_board.is_valid():
        raise ValueError("Only valid standard chess games are supported")
    moves = list(game.mainline_moves())
    if not moves or len(moves) > MAX_GAME_PLIES:
        raise ValueError("PGN must contain between 1 and 600 halfmoves")
    opening = _opening_info(game)
    white = game.headers.get("White", "White")
    black = game.headers.get("Black", "Black")
    stop = cancel_event if cancel_event is not None else threading.Event()
    if stop.is_set():
        return None
    if on_init:
        on_init({"total_moves": len(moves), "white_player": white, "black_player": black,
                 "opening": opening, "depth": stockfish_depth, "preview_depth": PREVIEW_DEPTH})

    # Each root retains its complete move history (repetition/draw legality).
    # Tasks reset their game token, so scheduling order and engine assignment
    # cannot affect a one-thread search's result.
    roots = []
    board = starting_board.copy()
    for move in moves:
        roots.append(board.copy())
        board.push(move)
    threads, hash_mb = settings.STOCKFISH_THREADS, settings.STOCKFISH_HASH_MB
    capacity = min(settings.STOCKFISH_REVIEW_WORKERS, max(1, (os.cpu_count() or 1) // threads))
    workers = min(len(moves), capacity)
    local = threading.local()
    engines: list[ReviewEngine] = []
    engine_lock = threading.Lock()
    preview_moves: list[AnalyzedMove] = []
    max_nodes = settings.STOCKFISH_REVIEW_MAX_NODES
    book_plies = opening.get("th_plies", 0)
    if engine_pool is not None:
        pool_key = review_engine_key(STOCKFISH_PATH, threads, hash_mb, capacity)
        borrowed = engine_pool.take(pool_key, workers)
    else:
        pool_key = None
        borrowed = []
    reusable = False
    network_dir: tempfile.TemporaryDirectory | None = None
    spawn_kwargs = {}

    def initialize_engine() -> None:
        with engine_lock:
            engine = borrowed.pop() if borrowed else None
        if engine is None:
            engine = ReviewEngine.popen_uci(STOCKFISH_PATH, **spawn_kwargs)
            try:
                if "UCI_ShowWDL" not in engine.options:
                    raise ValueError("Stockfish with UCI_ShowWDL support is required")
                engine.configure({"Threads": threads, "Hash": hash_mb, "UCI_ShowWDL": True})
            except BaseException:
                engine.close()
                raise
        with engine_lock:
            engines.append(engine)
        local.engine = engine

    try:
        if len(borrowed) < workers and sys.platform == "darwin" and os.uname().machine == "arm64":
            # Share immutable networks only among newly created engines in this
            # review. Borrowed processes already hold their read-only mappings.
            network_dir = tempfile.TemporaryDirectory(prefix="foresight-stockfish-")
            spawn_kwargs["env"] = {**os.environ, "SF_SHARED_NETWORK_DIR": network_dir.name}
        executor = ThreadPoolExecutor(max_workers=workers, initializer=initialize_engine)
        try:
            for phase, depth in (("preview", PREVIEW_DEPTH), ("refining", stockfish_depth)):
                if stop.is_set():
                    return None
                if on_phase:
                    on_phase(phase, depth)
                limit = _search_limit(depth, max_nodes)
                white_moves: list[AnalyzedMove] = []
                black_moves: list[AnalyzedMove] = []
                recent_tactics: dict[str, AnalyzedMove] = {}
                previous: AnalyzedMove | None = None

                def analyze(halfmove: int) -> AnalyzedMove | None:
                    if stop.is_set():
                        return None
                    prior = preview_moves[halfmove] if phase == "refining" else None
                    if prior is not None and prior.tier in (MoveGrade.BOOK, MoveGrade.FORCED):
                        return prior
                    neighbors = (None, None)
                    if (prior is not None and depth == DEFAULT_REVIEW_DEPTH
                            and _uses_review_neighbors(prior)):
                        neighbors = (preview_moves[halfmove - 1] if halfmove else None,
                                     preview_moves[halfmove + 1] if halfmove + 1 < len(moves) else None)
                    root = roots[halfmove]
                    analyzed = _analyze_move(
                        local.engine, root, moves[halfmove], halfmove, limit, halfmove < book_plies, object(),
                        refinement_max_nodes=max_nodes if phase == "refining" else None, preview=prior,
                        preview_neighbors=neighbors,
                    )
                    root.pop()
                    return analyzed

                if phase == "preview":
                    results = executor.map(analyze, range(len(moves)))
                else:
                    # Start the first unfinished root in play order to expose
                    # progress, then front-load expensive routes to reduce the tail.
                    # Fixed preview results do not occupy an engine task.
                    indices = [i for i, prior in enumerate(preview_moves) if prior.tier not in (MoveGrade.BOOK, MoveGrade.FORCED)]
                    order = indices[:1] + sorted(indices[1:], key=lambda i: _refinement_priority(preview_moves[i]), reverse=True)
                    futures = {i: executor.submit(analyze, i) for i in order}
                    results = (futures[i].result() if i in futures else prior for i, prior in enumerate(preview_moves))
                for analyzed in results:
                    if stop.is_set() or analyzed is None:
                        return None
                    # Workers may finish out of order. Only compare adjacent
                    # plies in this pass, never a final decision to a preview.
                    root = roots[analyzed.halfmove]
                    if previous is not None:
                        analyzed = _grade_reply(analyzed, previous, root)
                    analyzed = _credit_discovery(analyzed, recent_tactics, moves, root)
                    previous = analyzed
                    if phase == "preview":
                        preview_moves.append(analyzed)
                    (white_moves if analyzed.color == "white" else black_moves).append(analyzed)
                    if on_move:
                        on_move(analyzed.to_dict())
                if stop.is_set():
                    return None
                budget = limit.nodes if phase == "preview" else _precision_limit(depth, max_nodes).nodes
                result = BothPlayersAnalysisResult(game_id, depth,
                    PlayerAnalysisResult(white, "white", white_moves),
                    PlayerAnalysisResult(black, "black", black_moves), opening, engines[0].id.get("name", "Stockfish"), int(budget))
                if phase == "preview":
                    if on_preview:
                        on_preview(result)
                else:
                    reusable = True
                    return result
        except BaseException:
            stop.set()
            raise
        finally:
            executor.shutdown(wait=True, cancel_futures=True)
    finally:
        try:
            engines.extend(borrowed)
            if reusable and not stop.is_set() and engine_pool is not None:
                assert pool_key is not None
                engine_pool.release(pool_key, engines, capacity)
            else:
                for engine in engines:
                    engine.close()
        finally:
            if network_dir is not None:
                network_dir.cleanup()
    return None
