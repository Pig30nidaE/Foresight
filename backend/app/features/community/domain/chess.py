from io import StringIO

import chess
import chess.pgn


class _ValidateGame(chess.pgn.BaseVisitor[bool]):
    # The default GameBuilder logs illegal moves and returns a partial game.
    # Keep the parser's normal error propagation without retaining a move tree.
    def result(self) -> bool:
        return True


def validate_pgn_optional(pgn_text: str | None) -> None:
    if not pgn_text or not pgn_text.strip():
        return
    stream = StringIO(pgn_text)
    if not chess.pgn.read_game(stream, Visitor=_ValidateGame) or stream.read().strip():
        raise ValueError("Expected a single PGN game")


def validate_fen_optional(fen: str | None) -> None:
    if not fen or not fen.strip():
        return
    chess.Board(fen)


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


def thumbnail_fen_for_post(pgn_text: str | None, fen_initial: str | None, ply: int | None = None) -> str | None:
    """Use the author's selected position, defaulting to the end of the game."""
    if pgn_text and pgn_text.strip():
        try:
            diagram = _Diagram(ply)
            return chess.pgn.read_game(StringIO(pgn_text), Visitor=lambda: diagram)
        except _ReachedPly:
            return diagram.result()
        except ValueError:
            return None
    if fen_initial and fen_initial.strip():
        try:
            return chess.Board(fen_initial.strip()).fen()
        except ValueError:
            return None
    return None
