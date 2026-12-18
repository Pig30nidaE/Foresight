"""
Stockfish UCI 엔진 래퍼
────────────────────────────────────────────────────
python-chess chess.engine 모듈 사용 (동기 API)
asyncio.run_in_executor 로 비동기 호출

착수자 관점의 센티폰 손실과 승률 손실을 집계기에 전달합니다.
"""
from __future__ import annotations

import io
import math
import logging
import threading
from dataclasses import dataclass
from typing import Optional

import chess
import chess.pgn
import chess.engine

logger = logging.getLogger(__name__)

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

def _cp_to_win_pct(cp: Optional[int]) -> float:
    """센티폰 → 승률(0~100). Chess.com 공식과 동일."""
    if cp is None:
        return 50.0
    capped = max(-MATE_SCORE, min(MATE_SCORE, cp))
    return 50.0 + 50.0 * (2.0 / (1.0 + math.exp(-0.00368208 * capped)) - 1.0)


def _get_score_pov(info: dict, color: chess.Color) -> Optional[int]:
    """engine.analyse 결과에서 지정 색 관점 센티폰 반환."""
    try:
        return info["score"].pov(color).score(mate_score=MATE_SCORE)
    except Exception:
        return None


# ── 핵심 분석 함수 ────────────────────────────────────────────

def analyze_game_sync(
    engine: chess.engine.SimpleEngine,
    pgn_str: str,
    username: str,
    cancel: threading.Event,
    time_per_move: float = DEFAULT_TIME_PER_MOVE,
) -> list[MoveEval]:
    """Evaluate a single PGN, checking cancellation between bounded UCI calls."""
    game = chess.pgn.read_game(io.StringIO(pgn_str))
    if game is None:
        return []

    white_player = game.headers.get("White", "").lower()
    black_player = game.headers.get("Black", "").lower()
    uname = username.lower()

    if uname == white_player:
        target_color = chess.WHITE
    elif uname == black_player:
        target_color = chess.BLACK
    else:
        # 이름 부분 일치 시도 (e.g. Chess.com 접두사 차이)
        if any(uname in p for p in [white_player, black_player]):
            target_color = chess.WHITE if uname in white_player else chess.BLACK
        else:
            logger.debug(f"Player '{username}' not found in game ({white_player} vs {black_player})")
            return []

    results: list[MoveEval] = []

    board = game.board()
    limit = chess.engine.Limit(time=time_per_move)
    for move in game.mainline_moves():
        if cancel.is_set():
            return []
        if board.turn != target_color:
            board.push(move)
            continue
        before = engine.analyse(board, limit, game=game)
        if cancel.is_set():
            return []
        board.push(move)
        after = engine.analyse(board, limit, game=game)
        cp_before = _get_score_pov(before, target_color)
        cp_after = _get_score_pov(after, target_color)
        wpl_before = _cp_to_win_pct(cp_before)
        wpl_after = _cp_to_win_pct(cp_after)
        results.append(MoveEval(
            cp_loss=max(0, (cp_before or 0) - (cp_after or 0)),
            win_pct_loss=round(max(0.0, wpl_before - wpl_after), 2),
        ))
    return results
