from fastapi import APIRouter, Query

from app.api.routes.games import load_games
from app.models.schemas import PerformanceSummary, Platform
from app.features.dashboard.services.analysis import AnalysisService

router = APIRouter()
analysis_svc = AnalysisService()


@router.get("/performance/{platform}/{username}", response_model=PerformanceSummary)
async def get_performance_summary(
    platform: Platform,
    username: str,
    time_class: str = Query(default="blitz", description="bullet | blitz | rapid | classical"),
    max_games: int = Query(default=5000, ge=1, le=5000),
):
    """
    플레이어 퍼포먼스 요약 통계
    - 승률, 오프닝별 통계, 최근 트렌드 등
    """
    games = await load_games(platform, username, time_class, max_games, None, None)
    return analysis_svc.get_performance_summary(username, platform, games, time_class)


@router.get("/openings/{platform}/{username}")
async def get_opening_stats(
    platform: Platform,
    username: str,
    time_class: str = Query(default="blitz"),
    top_n: int = Query(default=10, ge=1, le=30),
    max_games: int = Query(default=5000, ge=1, le=5000),
):
    """
    오프닝별 통계 상위 N개
    """
    games = await load_games(platform, username, time_class, max_games, None, None)
    return analysis_svc.get_opening_stats(analysis_svc.build_rows(games), top_n)


@router.get("/opponent/{platform}/{username}")
async def get_opponent_analysis(
    platform: Platform,
    username: str,
    time_class: str = Query(default="blitz"),
    max_games: int = Query(default=5000, ge=1, le=5000),
):
    """
    상대 플레이어 분석 (대회 준비용)
    - 상대의 자주 쓰는 오프닝, 약점 분석
    """
    games = await load_games(platform, username, time_class, max_games, None, None)
    rows = analysis_svc.build_rows(games)
    total = len(rows)
    wins = sum(r["result"] == "win" for r in rows)
    losses = sum(r["result"] == "loss" for r in rows)
    return {
        "username": username,
        "platform": platform,
        "total_games_analyzed": total,
        "win_rate": round(wins / total * 100, 1) if total else 0,
        "loss_rate": round(losses / total * 100, 1) if total else 0,
        "frequent_openings": analysis_svc.get_opening_stats(rows, top_n=10),
        "result_trend": analysis_svc.get_result_trend(rows)[-20:],
    }
