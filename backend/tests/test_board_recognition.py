import chess
import pytest

from app.features.community.domain.board_recognition import _position_fen


def test_board_photo_preserves_plausible_castling_and_infers_checked_side():
    assert _position_fen(chess.STARTING_BOARD_FEN) == chess.STARTING_FEN
    placement = "4k3/8/8/8/8/8/4R3/4K3"
    assert _position_fen(placement) == f"{placement} b - - 0 1"
    placement = "4k3/8/8/8/8/8/4r3/4K3"
    assert _position_fen(placement) == f"{placement} w - - 0 1"


@pytest.mark.parametrize("placement", [
    "8/8/8/8/8/8/8/8",  # Blank photos can receive high confidence.
    "8/8/8/8/8/8/4k3/4K3",
    "4k3/8/8/8/8/8/8/P3K3",
])
def test_impossible_recognition_cannot_replace_a_position(placement):
    with pytest.raises(ValueError):
        _position_fen(placement)
