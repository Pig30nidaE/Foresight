"""Per-match, history-preserving Foresight v14 move review."""
from __future__ import annotations

from collections.abc import Iterator

import chess

from app.core.config import settings
from app.features.arena import review_policy as policy
from app.features.arena.review_engine import ReviewEngine
from app.features.arena.stockfish import find_stockfish
from app.shared.services import opening_db

REVIEW_SETTINGS = {
    "policy": policy.REVIEW_POLICY_VERSION,
    "engine": "Stockfish 18",
    "preview_depth": policy.PREVIEW_DEPTH,
    "depth": policy.DEFAULT_REVIEW_DEPTH,
    "preview_nodes": policy.SEARCH_NODES[policy.PREVIEW_DEPTH],
    "search_nodes": policy.SEARCH_NODES[policy.DEFAULT_REVIEW_DEPTH],
    "precision_nodes": policy.PRECISION_NODES[policy.DEFAULT_REVIEW_DEPTH],
    "max_nodes": 2_000_000,
    "threads": settings.STOCKFISH_THREADS,
    "hash_mb": settings.STOCKFISH_HASH_MB,
    "wdl": policy.WDL_MODEL,
}


def _is_book(board: chess.Board, move: chess.Move) -> bool:
    if not opening_db.is_loaded():
        return False
    root = board.root()
    if root.fen() != chess.Board().fen():
        return False
    for played in (*board.move_stack, move):
        root.push(played)
        if not opening_db.get_entry_by_epd(root.epd()):
            return False
    return True


def _serialize(result: policy.AnalyzedMove, stage: str, forced: bool) -> dict:
    played = result.played
    if played is None:
        raise ValueError("Review did not produce a played-move evaluation")
    score, wdl = played.score, played.wdl
    if result.color == "black":
        score, wdl = -score, -wdl
    return {
        "stage": stage,
        "cp": score.score(),
        "mate": score.mate(),
        "wdl": [wdl.wins, wdl.draws, wdl.losses],
        "best_uci": result.top_moves[0].uci if result.top_moves else None,
        "pv": [move.uci() for move in played.pv],
        "grade": result.tier.value if result.tier else None,
        "expected_loss": result.expected_score_loss,
        "forced": forced,
        "accuracy": policy._compute_accuracy([result]),
    }


class Reviewer:
    """Own one UCI process for the lifetime of a match."""

    def __enter__(self) -> Reviewer:
        engine = ReviewEngine.popen_uci(find_stockfish())
        try:
            if not engine.id.get("name", "").startswith("Stockfish 18"):
                raise ValueError("Stockfish 18 is required for arena review")
            if "UCI_ShowWDL" not in engine.options:
                raise ValueError("Stockfish UCI_ShowWDL support is required")
            engine.configure({"Threads": REVIEW_SETTINGS["threads"], "Hash": REVIEW_SETTINGS["hash_mb"],
                              "UCI_ShowWDL": True})
        except BaseException:
            engine.close()
            raise
        self._engine = engine
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self._engine.quit()

    def evaluate(self, board_before: chess.Board, move: chess.Move) -> Iterator[dict]:
        if move not in board_before.legal_moves:
            raise ValueError("Cannot review an illegal move")
        book = _is_book(board_before, move)
        forced = board_before.legal_moves.count() == 1
        max_nodes = REVIEW_SETTINGS["max_nodes"]
        preview = policy._analyze_move(
            self._engine, board_before.copy(), move, len(board_before.move_stack),
            policy._search_limit(policy.PREVIEW_DEPTH, max_nodes), book, object(),
        )
        yield _serialize(preview, "preview", forced)
        if preview.tier in (policy.MoveTier.TH, policy.MoveTier.TF):
            final = preview
        else:
            final = policy._analyze_move(
                self._engine, board_before.copy(), move, len(board_before.move_stack),
                policy._search_limit(policy.DEFAULT_REVIEW_DEPTH, max_nodes), book, object(),
                refinement_max_nodes=max_nodes, preview=preview,
            )
        yield _serialize(final, "final", forced)
