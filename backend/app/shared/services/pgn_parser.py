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


# python-chess searches for recognizable moves, skipping stray words and even
# unfinished comments. On user writes, account for every token before handing
# move legality (including variations) to its board-aware reader.
_PGN_TOKEN = re.compile(
    r"(?P<skip>\s+|;[^\r\n]*|^%[^\r\n]*|\{[^}]*\})"
    # python-chess ignores a tag followed by moves on the same line and
    # folds adjacent tags into the first value. Only pass it one complete tag.
    r'|(?P<header>^\[[A-Za-z0-9_]+[ \t]+"(?:[^"\\\r\n]|\\[^\r\n])*"\][ \t]*(?=\r?$))'
    r"|(?P<number>[0-9]+\.{1,3}|\.{3})|(?P<nag>\$[0-9]+|[!?]{1,2})"
    r"|[()*]|[^\s;\[\]{}()$!?*]+", re.MULTILINE,
)
_CASTLE = re.compile(r"(?:O-O(?:-O)?|0-0(?:-0)?)[+#]?")


def validated_pgn_stream(text: str) -> StringIO:
    """Give the token check and the chess reader the same logical lines."""
    text = text.removeprefix("\ufeff")
    if "\r" in text:
        text = text.replace("\r\n", "\n").replace("\r", "\n")
    offset = depth = 0
    has_move = finished = awaiting_move = False
    while offset < len(text):
        match = _PGN_TOKEN.match(text, offset)
        if not match:
            raise ValueError("Malformed PGN token or comment")
        offset = match.end()
        if match.lastgroup == "skip":
            continue
        token = match[0]
        if finished:
            raise ValueError("Unexpected text after game result")
        if match.lastgroup == "header":
            if has_move or depth or awaiting_move:
                raise ValueError("Invalid PGN header")
        elif match.lastgroup == "number":
            awaiting_move = True
        elif awaiting_move and token in ("(", ")", "1-0", "0-1", "1/2-1/2", "*"):
            raise ValueError("Missing PGN move")
        elif match.lastgroup == "nag":
            if not has_move:
                raise ValueError("Annotation without a move")
        elif token == "(":
            if not has_move:
                raise ValueError("Variation without a move")
            depth += 1
            has_move = False
        elif token == ")":
            if not depth or not has_move:
                raise ValueError("Invalid variation")
            depth -= 1
        elif token in ("1-0", "0-1", "1/2-1/2", "*"):
            if depth:
                raise ValueError("Result inside variation")
            finished = True
        elif chess.SAN_REGEX.fullmatch(token) or _CASTLE.fullmatch(token):
            has_move = True
            awaiting_move = False
        else:
            raise ValueError("Invalid PGN move")
    if depth or awaiting_move or not (has_move or finished):
        raise ValueError("Incomplete PGN")
    return StringIO(text)


class _AnalysisReader(chess.pgn.GameBuilder):
    def handle_error(self, error: Exception) -> None:
        # The default builder logs the player's position and returns a partial game.
        raise ValueError("Invalid PGN") from error


def read_analysis_game(text: str) -> tuple[chess.pgn.Game, chess.Board]:
    """Read one complete, legal standard game before submitting any engine work."""
    stream = validated_pgn_stream(text)
    game = chess.pgn.read_game(stream, Visitor=_AnalysisReader)
    if game is None or stream.read().strip():
        raise ValueError("Expected a single PGN game")
    board = game.board()
    if board.uci_variant != "chess" or board.chess960 or not board.is_valid():
        raise ValueError("Only valid standard chess games are supported")
    return game, board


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
