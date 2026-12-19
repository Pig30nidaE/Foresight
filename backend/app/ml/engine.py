"""
Stockfish UCI 엔진 래퍼
────────────────────────────────────────────────────
python-chess chess.engine 모듈 사용 (동기 API)
asyncio.run_in_executor 로 비동기 호출

착수자 관점의 센티폰 손실과 승률 손실을 집계기에 전달합니다.
"""
from __future__ import annotations

import math
import threading
from dataclasses import dataclass

import chess
import chess.engine

from app.models.schemas import GameSummary
from app.shared.services.pgn_parser import read_analysis_game

# 메이트 점수 대체값 (센티폰)
MATE_SCORE = 10_000

# 기본 수당 분석 시간 (초)
DEFAULT_TIME_PER_MOVE: float = 0.1


# ── 데이터 모델 ──────────────────────────────────────────────

@dataclass(slots=True)
class MoveEval:
    cp_loss: int
    win_pct_loss: float


# ── 유틸리티 ─────────────────────────────────────────────────

def _cp_to_win_pct(cp: int) -> float:
    """센티폰 → 승률(0~100). Chess.com 공식과 동일."""
    capped = max(-MATE_SCORE, min(MATE_SCORE, cp))
    return 50.0 + 50.0 * (2.0 / (1.0 + math.exp(-0.00368208 * capped)) - 1.0)


def _get_score_pov(info: chess.engine.InfoDict, color: chess.Color) -> int | None:
    """engine.analyse 결과에서 지정 색 관점 센티폰 반환."""
    score = info.get("score")
    return score.pov(color).score(mate_score=MATE_SCORE) if score is not None else None


# ── 핵심 분석 함수 ────────────────────────────────────────────

def analyze_game_sync(
    engine: chess.engine.SimpleEngine,
    record: GameSummary,
    username: str,
    cancel: threading.Event,
    time_per_move: float = DEFAULT_TIME_PER_MOVE,
) -> list[MoveEval]:
    """Evaluate a single PGN, checking cancellation between bounded UCI calls."""
    player = username.strip().lower()
    if cancel.is_set() or not record.pgn or not player:
        return []
    # Provider names identify the side even when an export omitted its tags.
    target_color = record.white.lower() == player
    if target_color == (record.black.lower() == player):
        return []
    try:
        game, board = read_analysis_game(record.pgn)
    except ValueError:
        return []
    opponent = "Black" if target_color == chess.WHITE else "White"
    if game.headers.get(opponent, "").strip().lower() == player:
        return []

    results: list[MoveEval] = []

    limit = chess.engine.Limit(time=time_per_move)
    for move in game.mainline_moves():
        if cancel.is_set():
            return []
        if board.turn != target_color:
            board.push(move)
            continue
        cp_before = _get_score_pov(engine.analyse(board, limit, game=game), target_color)
        if cancel.is_set():
            return []
        board.push(move)
        if cp_before is None:
            continue
        cp_after = _get_score_pov(engine.analyse(board, limit, game=game), target_color)
        if cancel.is_set():
            return []
        if cp_after is None:
            continue
        wpl_before = _cp_to_win_pct(cp_before)
        wpl_after = _cp_to_win_pct(cp_after)
        results.append(MoveEval(
            cp_loss=max(0, cp_before - cp_after),
            win_pct_loss=round(max(0.0, wpl_before - wpl_after), 2),
        ))
    return results
