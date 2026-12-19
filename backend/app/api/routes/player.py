import httpx
from fastapi import APIRouter, HTTPException
from app.models.schemas import PlayerProfile, Platform
from app.shared.services.chessdotcom import ChessDotComService
from app.shared.services.lichess import LichessService
from app.shared.services.platform_client import ProviderRateLimitedError

router = APIRouter()
chessdotcom_svc = ChessDotComService()
lichess_svc = LichessService()


def provider_error(exc: httpx.HTTPError | ProviderRateLimitedError) -> HTTPException:
    if isinstance(exc, ProviderRateLimitedError):
        return HTTPException(429, detail=str(exc), headers={"Retry-After": str(exc.retry_after)})
    if isinstance(exc, httpx.HTTPStatusError) and exc.response.status_code in (404, 410):
        return HTTPException(404, detail="Player not found")
    if isinstance(exc, httpx.TimeoutException):
        return HTTPException(504, detail="Player data provider timed out")
    return HTTPException(502, detail="Player data provider unavailable")


@router.get("/{platform}/{username}", response_model=PlayerProfile)
async def get_player_profile(
    platform: Platform,
    username: str,
):
    """
    Chess.com 또는 Lichess 플레이어 프로필 조회
    - platform: chess.com | lichess
    """
    try:
        if platform == Platform.chessdotcom:
            return await chessdotcom_svc.get_player_profile(username)
        return await lichess_svc.get_player_profile(username)
    except (ProviderRateLimitedError, httpx.HTTPError) as exc:
        raise provider_error(exc) from exc
