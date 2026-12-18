"""Recognize a photographed position without cropping away the edges of the board."""

from functools import cache
from typing import TypedDict

import chess

from app.shared.image_validation import open_upload_image


class BoardRecognitionResult(TypedDict):
    fen: str
    confidence: float


class RecognitionUnavailable(RuntimeError):
    pass


@cache
def _predictor():
    # The lightweight development install omits the optional inference runtime.
    try:
        from chessimg2pos import load_predictor

        return load_predictor()
    except (ImportError, OSError, RuntimeError) as exc:
        raise RecognitionUnavailable from exc


def _position_fen(placement: str) -> str:
    # A still image carries no move history. Keep White as the default unless
    # the black king is in check. python-chess removes impossible castling rights.
    board = chess.Board(f"{placement} w KQkq - 0 1")
    board.castling_rights = board.clean_castling_rights()
    if not board.is_valid():
        board.turn = chess.BLACK
        if not board.is_valid():
            raise ValueError("No legal chess position detected")
    return board.fen()


def recognize_board_from_image(image_bytes: bytes) -> BoardRecognitionResult:
    # The v2 locator needs the entire image, especially for portrait screenshots.
    with open_upload_image(image_bytes, ("JPEG", "PNG", "WEBP")) as image:
        result = _predictor().predict(image)
    return BoardRecognitionResult(
        fen=_position_fen(result["fen"]),
        confidence=min(result["confidence"], result["orientation_confidence"]),
    )
