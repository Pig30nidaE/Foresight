"""PGN annotations and one player's mainline clocks without retaining the game tree."""
from __future__ import annotations

import math
import re
from dataclasses import dataclass
from io import StringIO

import chess.pgn

from app.models.schemas import GameSummary

# Ten digits already cover centuries in seconds. Ignore corrupt fields rather
# than overflowing a clock calculation or discarding the rest of a valid game.
_TIME = re.compile(r"\[%(clk|emt)\s+(\d{1,10}):([0-5]\d):([0-5]\d(?:\.\d+)?)\]")
TIME_CONTROL = re.compile(r"(\d{1,10})(?:\+(\d{1,10}))?")
_EVAL = re.compile(r"\[%eval\s+([+-]?\d+(?:\.\d*)?|[+-]?#\d+|#[+-]\d+)(?:,\d+)?\]")
_THRESHOLDS = {"ultrabullet": 3, "bullet": 5, "blitz": 15, "rapid": 60, "classical": 120}


def clock_tags(comment: str):
    for token, hours, minutes, seconds in _TIME.findall(comment):
        yield token, int(hours) * 3600 + int(minutes) * 60 + float(seconds)


def parse_cp_evals(pgn: str | None) -> list[float | None] | None:
    if not pgn or "[%eval" not in pgn:
        return None
    scores = []
    for raw in _EVAL.findall(pgn):
        if "#" in raw:
            scores.append(-999.0 if "-" in raw else 999.0)
        else:
            value = float(raw)
            scores.append(value if math.isfinite(value) else None)
    return scores or None


@dataclass(slots=True)
class ClockMove:
    number: int
    phase: str
    time_spent: float | None
    pressure: bool
    judgment: str | None


def _material_phase(board: chess.Board) -> str:
    pieces = (board.knights | board.bishops | board.rooks | board.queens).bit_count()
    if not board.queens or pieces <= 6:
        return "endgame"
    if pieces <= 12 or board.fullmove_number > 14:
        return "middlegame"
    return "opening"


class _NoClocks(Exception):
    """A legal first move counts the game; no clock annotations follow."""


class _ClockReader(chess.pgn.BaseVisitor[list[ClockMove] | None]):
    def __init__(self, game: GameSummary, username: str, threshold: float):
        self.game = game
        self.username = username
        self.threshold = threshold
        self.has_clocks = "[%clk" in game.pgn
        self.headers = {}
        self.moves = []
        self.ply = 0
        self.mine = False
        self.clock = None
        self.elapsed = None
        self.previous = None

    def visit_header(self, tagname: str, tagvalue: str) -> None:
        if tagname in ("TimeControl", "White", "Black"):
            self.headers[tagname] = tagvalue

    def end_headers(self) -> None:
        control = TIME_CONTROL.fullmatch(self.headers.get("TimeControl", "").strip())
        self.increment = float(control.group(2) or 0) if control else 0
        if self.threshold <= 0:
            default = max(5, min(120, round(float(control.group(1)) / 10, 1))) if control else 30
            self.threshold = _THRESHOLDS.get(self.game.time_class.lower().replace(" ", ""), default)
        # The supplier may know the account even if an export omitted its tags.
        for white, black in ((self.game.white, self.game.black),
                             (self.headers.get("White", ""), self.headers.get("Black", ""))):
            if white.lower() == self.username:
                self.color = chess.WHITE
                return
            if black.lower() == self.username:
                self.color = chess.BLACK
                return
        self.color = None

    def begin_variation(self):
        return chess.pgn.SKIP

    def visit_move(self, board: chess.Board, move: chess.Move) -> None:
        self._finish_move()
        self.ply += 1
        if not self.has_clocks or self.color is None:
            raise _NoClocks
        self.mine = board.turn == self.color
        if self.mine:
            self.number = board.fullmove_number
            self.clock = self.elapsed = None

    def visit_board(self, board: chess.Board) -> None:
        if self.mine:
            self.phase = _material_phase(board)

    def visit_comment(self, comment: str) -> None:
        if not self.mine:
            return
        for token, value in clock_tags(comment):
            if token == "clk":
                self.clock = value
            else:
                self.elapsed = value

    def _finish_move(self) -> None:
        if not self.mine:
            return
        # A missing clock breaks the delta chain, not the other player's clock.
        previous, self.previous = self.previous, self.clock
        if self.clock is None:
            return
        spent = self.elapsed
        if spent is None and previous is not None:
            delta = previous + self.increment - self.clock
            if delta >= 0:
                spent = delta
        judgment = None
        analysis = self.game.move_analysis
        if analysis and self.ply <= len(analysis):
            item = analysis[self.ply - 1]
            detail = item.get("judgment") if isinstance(item, dict) else None
            if isinstance(detail, dict) and isinstance(detail.get("name"), str):
                judgment = detail["name"]
        self.moves.append(ClockMove(self.number, self.phase, spent, self.clock < self.threshold, judgment))

    def result(self) -> list[ClockMove] | None:
        self._finish_move()
        return self.moves if self.ply else None


def clock_moves(game: GameSummary, username: str, threshold: float) -> list[ClockMove] | None:
    """None means no usable game. An empty list means no matching player clocks."""
    if not game.pgn:
        return None
    reader = _ClockReader(game, username, threshold)
    try:
        return chess.pgn.read_game(StringIO(game.pgn), Visitor=lambda: reader)
    except _NoClocks:
        return []
    except ValueError:
        return None
