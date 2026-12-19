import re
from collections import OrderedDict
from hashlib import sha256
from io import StringIO
from threading import Lock

import chess
import chess.pgn

from app.shared.services.pgn_parser import validate_pgn_structure


class _ValidateGame(chess.pgn.BaseVisitor[bool]):
    # The default GameBuilder logs illegal moves and returns a partial game.
    # Keep the parser's normal error propagation without retaining a move tree.
    def result(self) -> bool:
        return True


def validate_pgn_optional(pgn_text: str | None) -> None:
    if not pgn_text or not pgn_text.strip():
        return
    validate_pgn_structure(pgn_text)
    stream = StringIO(pgn_text)
    if not chess.pgn.read_game(stream, Visitor=_ValidateGame) or stream.read().strip():
        raise ValueError("Expected a single PGN game")


def validate_fen_optional(fen: str | None) -> None:
    if not fen or not fen.strip():
        return
    board = chess.Board(fen)
    # Diagrams may be incomplete, but their placement must round-trip through
    # the editor, which cannot represent a second king or variant markers.
    pieces, *fields = fen.split()
    if pieces != board.board_fen() or pieces.count("K") > 1 or pieces.count("k") > 1:
        raise ValueError("Invalid diagram placement")
    if len(fields) >= 2 and not re.fullmatch(r"-|K?Q?k?q?", fields[1]):
        raise ValueError("Invalid castling rights")
    if board.ep_square is not None and chess.square_rank(board.ep_square) != (5 if board.turn else 2):
        raise ValueError("Invalid en passant square")
    if any(not re.fullmatch(r"[0-9]{1,6}", token) for token in fields[3:]) or (len(fields) == 5 and not int(fields[4])):
        raise ValueError("Invalid FEN counters")


class _ReachedPly(Exception):
    """Stop parsing once the requested diagram is known."""


class _Diagram(chess.pgn.BaseVisitor[str]):
    def __init__(self, ply: int | None):
        self.ply = ply

    def begin_variation(self):
        return chess.pgn.SKIP

    def visit_board(self, board: chess.Board) -> None:
        self.board = board
        if len(board.move_stack) == self.ply:
            raise _ReachedPly

    def result(self) -> str:
        return self.board.fen()


# Only published diagrams are shared. Retain neither the PGN nor its annotations.
_MAX_CACHED_PGN_CHARS = 16_384  # Avoid encoding long comment blocks just to look up a diagram.
_diagrams: OrderedDict[tuple[bytes, int | None], str] = OrderedDict()
_diagram_lock = Lock()


def thumbnail_fen_for_post(
    pgn_text: str | None, fen_initial: str | None, ply: int | None = None, *, published: bool = False,
) -> str | None:
    """Use the author's selected position, defaulting to the end of the game."""
    if pgn_text and not pgn_text.isspace():
        key = None
        if published and ply != 0 and len(pgn_text) <= _MAX_CACHED_PGN_CHARS:
            key = sha256(pgn_text.encode()).digest(), ply
            with _diagram_lock:
                if cached := _diagrams.get(key):
                    _diagrams.move_to_end(key)
                    return cached
        diagram = _Diagram(ply)
        try:
            fen = chess.pgn.read_game(StringIO(pgn_text), Visitor=lambda: diagram)
        except _ReachedPly:
            fen = diagram.result()
        except ValueError:
            return None
        if key is not None and fen:
            with _diagram_lock:
                _diagrams[key] = fen
                _diagrams.move_to_end(key)
                if len(_diagrams) > 512:
                    _diagrams.popitem(last=False)
        return fen
    if fen_initial and fen_initial.strip():
        try:
            return chess.Board(fen_initial.strip()).fen()
        except ValueError:
            return None
    return None
