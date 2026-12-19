import httpx
from fastapi import APIRouter, Query
from typing import List, Optional
from app.api.routes.player import chessdotcom_svc, lichess_svc, provider_error
from app.features.profile.services.review_proof import sign_review_game
from app.models.schemas import GameSummary, Platform
from app.shared.services.platform_client import ProviderRateLimitedError

router = APIRouter()


async def load_games(
    platform: Platform, username: str, time_class: str | None, max_games: int,
    since_ms: int | None, until_ms: int | None, *, refresh: bool = False,
) -> list[GameSummary]:
    if since_ms is not None and until_ms is not None and since_ms > until_ms:
        return []
    try:
        if platform == Platform.chessdotcom:
            return await chessdotcom_svc.get_recent_games(
                username, max_games, time_class=time_class, refresh=refresh,
                since_ts=-(-since_ms // 1000) if since_ms is not None else None,
                until_ts=until_ms // 1000 if until_ms is not None else None,
            )
        return await lichess_svc.get_recent_games(
            username, max_games, perf_type=time_class, since_ms=since_ms, until_ms=until_ms,
            clocks=True, evals=False, refresh=refresh,
        )
    except (ProviderRateLimitedError, httpx.HTTPError) as exc:
        raise provider_error(exc) from exc


@router.get("/{platform}/{username}", response_model=List[GameSummary])
async def get_recent_games(
    platform: Platform,
    username: str,
    max_games: int = Query(default=50, ge=1, le=500),
    time_class: Optional[str] = Query(default=None, description="all (standard live), blitz, bullet, rapid, classical"),
    refresh: bool = False,
    since_ms: Optional[int] = Query(default=None, description="Unix 밀리초 (하한)"),
    until_ms: Optional[int] = Query(default=None, description="Unix 밀리초 (상한)"),
    game_id: str | None = Query(default=None, min_length=1, max_length=120, pattern=r"^[^\x00]+$"),
):
    """
    플레이어의 최근 게임 N개 조회 (레이팅 및 CP eval 포함)
    - platform: chess.com | lichess
    - max_games: 최대 게임 수 (기본 50, 최대 500)
    - time_class: 특정 타입만 필터 (선택)
    - since_ms / until_ms: 기간 필터 (Unix 밀리초)
    """
    games = await load_games(platform, username, time_class, max_games, since_ms, until_ms, refresh=refresh)
    if game_id is not None:
        # A deep link needs just one signed PGN, even when many games ended in
        # the same second. Keep the full window available to the history cache.
        match = next((game for game in games if game.game_id == game_id), None)
        if match is None:
            return []
        games = [match]
    # Don't mutate objects held by the public history cache or used by statistics.
    return [
        game.model_copy(update={"review_proof": sign_review_game(game, username)}) if game.pgn else game
        for game in games
    ]
