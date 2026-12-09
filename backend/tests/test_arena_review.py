"""Integration coverage against the configured Stockfish 18 executable."""
import chess

from app.features.arena.review import REVIEW_SETTINGS, Reviewer


def test_review_stream_preserves_history_and_emits_white_pov():
    board = chess.Board()
    for uci in ("e2e4", "e7e5", "g1f3"):
        board.push_uci(uci)
    before = board.copy()
    move = chess.Move.from_uci("b8c6")
    with Reviewer() as reviewer:
        reviews = list(reviewer.evaluate(board, move))
    assert board == before
    assert board.move_stack == before.move_stack
    assert [review["stage"] for review in reviews] == ["preview", "final"]
    assert REVIEW_SETTINGS["policy"] == "review-v14"
    for review in reviews:
        assert (review["cp"] is None) != (review["mate"] is None)
        assert sum(review["wdl"]) == 1000
        assert review["best_uci"] in {candidate.uci() for candidate in board.legal_moves}
        assert review["pv"][0] == move.uci()
        assert review["expected_loss"] is None or 0 <= review["expected_loss"] <= 1
        assert review["accuracy"] is None or 0 <= review["accuracy"] <= 100
