from __future__ import annotations

import io
from dataclasses import dataclass
from threading import Event
from typing import List, Optional

import chess.pgn

from app.models.schemas import GameResult, GameSummary


@dataclass
class TacticalPatternResult:
    situation_id: int
    chart_data: Optional[dict]


class _IsolatedPawnReader(chess.pgn.BaseVisitor[bool]):
    _ADVANCED = ((chess.WHITE, sum(chess.BB_RANKS[3:])), (chess.BLACK, sum(chess.BB_RANKS[:5])))

    def __init__(self) -> None:
        self.found = False

    def begin_variation(self):
        return chess.pgn.SKIP

    def visit_board(self, board: chess.Board) -> None:
        if self.found or not board.move_stack:
            return
        for color, advanced in self._ADVANCED:
            pawns = board.pawns & board.occupied_co[color]
            central = pawns & advanced
            if ((central & chess.BB_FILE_D and not pawns & (chess.BB_FILE_C | chess.BB_FILE_E))
                    or (central & chess.BB_FILE_E and not pawns & (chess.BB_FILE_D | chess.BB_FILE_F))):
                self.found = True
                return

    def result(self) -> bool:
        return self.found


class TacticalAnalysisService:
    """Compare scores with and without an advanced isolated central pawn."""

    IQP_SITUATION_ID = 10

    def _has_iqp(self, pgn: str | None) -> bool:
        if not pgn or not pgn.strip():
            return False
        try:
            return bool(chess.pgn.read_game(io.StringIO(pgn), Visitor=_IsolatedPawnReader))
        except ValueError:
            # Never classify a partial line or log the position on an illegal move.
            return False

    def _score_game(self, result: GameResult) -> float:
        if result == GameResult.win:
            return 1.0
        if result == GameResult.draw:
            return 0.5
        return 0.0

    def _p_positional(
        self, games: List[GameSummary], *,
        progress_callback=None, cancel_event: Event | None = None,
    ) -> List[TacticalPatternResult]:
        total = len(games)
        iqp_ids = []
        iqp_score = other_score = 0.0
        percent = 35
        for index, game in enumerate(games, 1):
            if cancel_event is not None and cancel_event.is_set():
                raise InterruptedError("Tactical analysis stopped")
            score = self._score_game(game.result)
            if self._has_iqp(game.pgn):
                iqp_ids.append(game.game_id)
                iqp_score += score
            else:
                other_score += score
            if progress_callback is not None and index < total:
                next_percent = 35 + 65 * index // total
                if next_percent > percent:
                    percent = next_percent
                    progress_callback(percent, "analyzing", "전술 패턴을 정리 중", index, total)

        other_count = total - len(iqp_ids)
        iqp_avg = round(iqp_score / len(iqp_ids), 3) if iqp_ids else 0.0
        other_avg = round(other_score / other_count, 3) if other_count else 0.0
        chart_data = {
            "type": "iqp_comparison",
            "my_iqp_count": len(iqp_ids),
            "none_iqp_count": other_count,
            "my_iqp_games": iqp_ids,
            "my_vs_none_diff": round(iqp_avg - other_avg, 3),
            "my_quality_avg": iqp_avg,
            "none_quality_avg": other_avg,
        }

        return [
            TacticalPatternResult(
                situation_id=self.IQP_SITUATION_ID,
                chart_data=chart_data,
            )
        ]

    def analyze(
        self, games: List[GameSummary], username: str, *,
        progress_callback=None, cancel_event: Event | None = None,
    ) -> dict:
        if progress_callback is not None:
            progress_callback(35, "analyzing", "전술 패턴을 정리 중", 0, len(games))

        positional = self._p_positional(games, progress_callback=progress_callback, cancel_event=cancel_event)
        payload = {
            "username": username,
            "total_games": len(games),
            "patterns": [
                {
                    "situation_id": item.situation_id,
                    "chart_data": item.chart_data,
                }
                for item in positional
            ],
        }

        if progress_callback is not None:
            progress_callback(100, "completed", "전술 분석 완료", len(games), len(games))
        return payload
