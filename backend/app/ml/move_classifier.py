"""
수 품질 분류기
────────────────────────────────────────────────────
Stockfish 센티폰 평가를 기반으로 각 수를:
  Best / Excellent / Good / Inaccuracy / Mistake / Blunder
로 분류하고 게임별·전체 통계를 집계한다.

분류 기준: 승률 손실 구간의 하한은 포함하고 상한은 제외한다.

정확도: 103.1668 × exp(-0.04354 × avg_wpl) - 3.1669  (Chess.com 원본 공식)
  → avg_wpl: 분석된 수의 승률 손실 산술평균
"""
from __future__ import annotations

import math
import threading
from dataclasses import dataclass, field
from itertools import islice
from typing import List

import chess.engine

from app.ml.engine import analyze_game_sync
from app.ml.stockfish import find_stockfish
from app.models.schemas import GameSummary

STOCKFISH_PATH = find_stockfish()

THRESHOLDS: list[tuple[str, float, float]] = [
    ("Best",        0.0,   2.0),
    ("Excellent",   2.0,   5.0),
    ("Good",        5.0,  10.0),
    ("Inaccuracy", 10.0,  20.0),
    ("Mistake",    20.0,  50.0),
    ("Blunder",    50.0, 101.0),
]

CATEGORY_META: dict[str, dict] = {
    "Best":       {"emoji": "★",  "color": "#10b981"},
    "Excellent":  {"emoji": "!",  "color": "#34d399"},
    "Good":       {"emoji": "⊙",  "color": "#6ee7b7"},
    "Inaccuracy": {"emoji": "?!", "color": "#f59e0b"},
    "Mistake":    {"emoji": "?",  "color": "#f97316"},
    "Blunder":    {"emoji": "??", "color": "#ef4444"},
}


# ── 결과 데이터 모델 ─────────────────────────────────────────

@dataclass
class CategoryResult:
    category: str
    emoji: str
    color: str
    count: int
    percentage: float


@dataclass
class MoveQualityStats:
    username: str
    platform: str
    time_class: str
    games_analyzed: int
    total_moves: int
    accuracy: float                      # 0~100, Chess.com 방식
    acpl: float                          # 평균 센티폰 손실
    categories: List[CategoryResult] = field(default_factory=list)


# ── 유틸리티 ─────────────────────────────────────────────────

def classify_move(win_pct_loss: float) -> str:
    """승률 손실(0~100) → 수 품질 범주."""
    for category, lo, hi in THRESHOLDS:
        if lo <= win_pct_loss < hi:
            return category
    return "Blunder"


def accuracy_from_avg_wpl(avg_wpl: float) -> float:
    """
    Chess.com 원본 정확도 공식 (0~100 클리핑).
    avg_wpl: TH/TF 제외 수의 win% loss 산술평균.
    """
    raw = 103.1668 * math.exp(-0.04354 * avg_wpl) - 3.1669
    return round(max(0.0, min(100.0, raw)), 1)


def _empty_stats(username: str, platform: str, time_class: str) -> MoveQualityStats:
    return MoveQualityStats(
        username=username,
        platform=platform,
        time_class=time_class,
        games_analyzed=0,
        total_moves=0,
        accuracy=0.0,
        acpl=0.0,
        categories=[
            CategoryResult(
                category=cat,
                emoji=CATEGORY_META[cat]["emoji"],
                color=CATEGORY_META[cat]["color"],
                count=0,
                percentage=0.0,
            )
            for cat, _, _ in THRESHOLDS
        ],
    )


# ── 핵심 집계 함수 ────────────────────────────────────────────

def analyze_games_sync(
    games: list[GameSummary],
    username: str,
    max_games: int = 5,
    time_per_move: float = 0.1,
    platform: str = "chess.com",
    time_class: str = "bullet",
    *,
    cancel: threading.Event,
) -> MoveQualityStats:
    """Use one process per request. Each PGN starts a new UCI game."""
    counts = {category: 0 for category, _, _ in THRESHOLDS}
    total_cp_loss = total_wpl = 0.0
    total_moves = games_analyzed = 0
    valid = (game for game in games if game.pgn and game.time_class == time_class)
    if cancel.is_set():
        return _empty_stats(username, platform, time_class)

    with chess.engine.SimpleEngine.popen_uci(STOCKFISH_PATH) as engine:
        for game in islice(valid, max_games):
            if cancel.is_set():
                break
            moves = analyze_game_sync(engine, game, username, cancel, time_per_move)
            if not moves:
                continue
            games_analyzed += 1
            total_moves += len(moves)
            for move in moves:
                counts[classify_move(move.win_pct_loss)] += 1
                total_cp_loss += move.cp_loss
                total_wpl += move.win_pct_loss

    if not total_moves:
        return _empty_stats(username, platform, time_class)
    categories = [
        CategoryResult(
            category=cat,
            emoji=CATEGORY_META[cat]["emoji"],
            color=CATEGORY_META[cat]["color"],
            count=counts[cat],
            percentage=round(counts[cat] / total_moves * 100, 1),
        )
        for cat, _, _ in THRESHOLDS
    ]
    return MoveQualityStats(
        username=username, platform=platform, time_class=time_class,
        games_analyzed=games_analyzed, total_moves=total_moves,
        accuracy=accuracy_from_avg_wpl(total_wpl / total_moves),
        acpl=round(total_cp_loss / total_moves, 1), categories=categories,
    )