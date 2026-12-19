"""
Lichess API 연동 서비스
Docs: https://lichess.org/api
공개 게임은 토큰 없이 접근 가능
"""
from __future__ import annotations

import logging
import httpx
import re
from datetime import datetime, timezone
from typing import List, Optional
from urllib.parse import quote

from app.core.config import settings
from app.models.schemas import PlayerProfile, GameSummary, GameResult, Platform
from app.shared.services import opening_db
from app.shared.services.platform_client import (
    GameHistoryCache, ProviderRateLimitedError, ProviderRequests, provider_accuracy, provider_field, provider_object,
)

# PGN CP eval 추출 (Lichess evals=true 요청 시 포함됨)
_RE_EVAL = re.compile(r'\[%eval\s+([+-]?(?:\d+\.?\d*|#[+-]?\d+))\]')

logger = logging.getLogger(__name__)


class LichessRateLimitedError(ProviderRateLimitedError):
    """All Lichess API traffic must pause after a 429."""


def _build_pgn(raw: dict, w_disp: str, b_disp: str, played_at: str) -> Optional[str]:
    """Reconstruct exports lacking pgnInJson from SAN and centisecond clocks."""
    moves_str = (provider_field(raw, "moves", str) or "").strip()
    if not moves_str:
        return None

    winner = raw.get("winner")
    if winner == "white":
        result_str = "1-0"
    elif winner == "black":
        result_str = "0-1"
    else:
        result_str = "1/2-1/2"

    date_str = played_at[:10].replace("-", ".") if played_at else "????.??.??"

    tc_obj = provider_field(raw, "clock", dict)
    initial = provider_field(tc_obj, "initial", int)
    increment = provider_field(tc_obj, "increment", int)
    tc_str = f"{initial}+{increment}" if initial is not None and increment is not None else "-"

    opening = raw.get("opening") or {}
    eco = opening.get("eco", "")
    opening_name = opening.get("name", "")

    lines = [
        f'[Event "Lichess {raw.get("speed", "")}"]',
        f'[Site "https://lichess.org/{raw.get("id", "")}"]',
        f'[Date "{date_str}"]',
        f'[White "{w_disp}"]',
        f'[Black "{b_disp}"]',
        f'[Result "{result_str}"]',
        f'[TimeControl "{tc_str}"]',
    ]
    for side in ("white", "black"):
        player = raw["players"].get(side)
        if not isinstance(player, dict):
            continue
        if player.get("rating") is not None:
            lines.append(f'[{side.title()}Elo "{player["rating"]}"]')
        change = provider_field(player, "ratingDiff", int)
        if change is not None:
            lines.append(f'[{side.title()}RatingDiff "{change:+d}"]')
    if eco:
        lines.append(f'[ECO "{eco}"]')
    if opening_name:
        lines.append(f'[Opening "{opening_name}"]')
    lines.append("")  # blank line before moves

    move_tokens = moves_str.split()
    clocks = provider_field(raw, "clocks", list)  # centiseconds, alternates white/black
    parts: list = []
    move_num = 1
    for i, san in enumerate(move_tokens):
        if i % 2 == 0:
            parts.append(f"{move_num}.")
        parts.append(san)
        # A missing clock belongs to this ply. Never shift later clocks to fill it.
        clock = clocks[i] if clocks and i < len(clocks) else None
        if type(clock) is int and clock >= 0:
            total_s, fraction = divmod(clock, 100)
            h, remainder = divmod(total_s, 3600)
            m, s = divmod(remainder, 60)
            suffix = f".{fraction:02d}" if fraction else ""
            parts.append(f"{{[%clk {h}:{m:02d}:{s:02d}{suffix}]}}")
        if i % 2 == 1:
            move_num += 1
    parts.append(result_str)
    lines.append(" ".join(parts))

    return "\n".join(lines)


def _parse_cp_evals(pgn: str) -> Optional[List[Optional[float]]]:
    """PGN에서 %eval 어노테이션을 파싱해 수별 CP 평가 리스트 반환."""
    if not pgn:
        return None
    matches = _RE_EVAL.findall(pgn)
    if not matches:
        return None
    result: List[Optional[float]] = []
    for m in matches:
        if "#" in m:
            result.append(999.0 if "-" not in m else -999.0)
        else:
            try:
                result.append(float(m))
            except ValueError:
                result.append(None)
    return result if result else None


def _lichess_ts_to_iso(ts: object) -> str:
    """Lichess createdAt (Unix 밀리초 정수) → ISO 8601 문자열."""
    if ts is None:
        return ""
    if type(ts) is not int:
        raise httpx.DecodingError("Invalid Lichess game timestamp")
    try:
        return datetime.fromtimestamp(ts / 1000, tz=timezone.utc).isoformat()
    except (OverflowError, ValueError, OSError) as exc:
        raise httpx.DecodingError("Invalid Lichess game timestamp") from exc


def _normalize_username(username: str) -> str:
    return (username or "").strip()


def _api_username(username: str) -> str:
    """Lichess API는 사용자 id를 소문자로 취급."""
    return _normalize_username(username).lower()


def _quote_user_path(username: str) -> str:
    """URL 경로용 (특수문자 안전)."""
    return quote(_api_username(username), safe="")


def _side_identity(side: dict) -> tuple[str, str]:
    user = provider_field(side, "user", dict)
    uid = provider_field(user, "id", str) or ""
    name = provider_field(user, "name", str) or uid
    return uid.strip().lower(), name or ("Stockfish" if side.get("aiLevel") is not None else "?")


class LichessService:
    BASE_URL = settings.LICHESS_BASE_URL
    _history = GameHistoryCache()
    _requests = ProviderRequests("Lichess", LichessRateLimitedError)

    def _user_agent(self) -> str:
        if settings.LICHESS_USER_AGENT.strip():
            return settings.LICHESS_USER_AGENT.strip()
        return f"{settings.PROJECT_NAME}/1.0 (lichess.org/api; chess analytics)"

    def _get_headers(self, *, accept: str = "application/x-ndjson") -> dict:
        headers = {"Accept": accept, "User-Agent": self._user_agent()}
        if settings.LICHESS_API_TOKEN:
            headers["Authorization"] = f"Bearer {settings.LICHESS_API_TOKEN}"
        return headers

    async def get_player_profile(self, username: str) -> PlayerProfile:
        """플레이어 기본 프로필 조회"""
        uid = _quote_user_path(username)
        async with httpx.AsyncClient(timeout=15, trust_env=False) as client:
            resp = await self._requests.get(
                client,
                f"{self.BASE_URL}/user/{uid}",
                headers=self._get_headers(accept="application/json"),
            )

        data = provider_object(resp.content)
        canonical = data.get("username") or data.get("id")
        perfs = data.get("perfs", {})
        if not isinstance(canonical, str) or not canonical or not isinstance(perfs, dict):
            raise httpx.DecodingError("Invalid Lichess profile")
        profile = data.get("profile") if isinstance(data.get("profile"), dict) else {}
        avatar_url: Optional[str] = None
        if isinstance(profile.get("image"), str) and profile["image"].startswith("http"):
            avatar_url = profile["image"]

        def _perf_games(key: str) -> Optional[int]:
            try:
                return perfs[key].get("games", None)
            except (KeyError, TypeError):
                return None

        games_bullet    = _perf_games("bullet")
        games_blitz     = _perf_games("blitz")
        games_rapid     = _perf_games("rapid")
        games_classical = _perf_games("classical")
        tc_counts = {
            "bullet": games_bullet or 0,
            "blitz": games_blitz or 0,
            "rapid": games_rapid or 0,
            "classical": games_classical or 0,
        }
        preferred = max(tc_counts, key=lambda k: tc_counts[k]) if any(tc_counts.values()) else None

        return PlayerProfile(
            username=str(canonical),
            platform=Platform.lichess,
            rating_rapid=perfs.get("rapid", {}).get("rating"),
            rating_blitz=perfs.get("blitz", {}).get("rating"),
            rating_bullet=perfs.get("bullet", {}).get("rating"),
            rating_classical=perfs.get("classical", {}).get("rating"),
            country=profile.get("flag") or profile.get("country") or data.get("country"),
            avatar_url=avatar_url,
            joined=str(data.get("createdAt", "")),
            games_bullet=games_bullet,
            games_blitz=games_blitz,
            games_rapid=games_rapid,
            games_classical=games_classical,
            preferred_time_class=preferred,
        )

    async def get_recent_games(
        self,
        username: str,
        max_games: int = 100,
        perf_type: Optional[str] = None,  # bullet, blitz, rapid, classical
        since_ms: Optional[int] = None,  # Unix milliseconds
        until_ms: Optional[int] = None,  # Unix milliseconds
        *,
        clocks: bool = True,
        evals: bool = False,
        refresh: bool = False,
    ) -> List[GameSummary]:
        """게임 목록 조회 (ndjson 스트림). since_ms/until_ms 로 기간 필터링 가능.

        clocks=True: PGN에 %clk 어노테이션 포함 (시간 압박 분석용).
        evals=True: Lichess Stockfish 평가 포함 (기본 False — 자체 Stockfish 사용).
        """
        fetch_max = min(max(max_games, 1), 5000)
        uname = _api_username(username)
        cache_key = (uname, perf_type, since_ms, until_ms, clocks, evals)

        async def load() -> tuple[list[GameSummary], bool]:
            params = {
                "max": fetch_max,
                "opening": "true",
                "accuracy": "true",
                "moves": "true",
                "pgnInJson": "true",
                "lastFen": "true",
                "clocks": "true" if clocks else "false",
                "evals": "true" if evals else "false",
            }
            if perf_type:
                params["perfType"] = "bullet,blitz,rapid,classical" if perf_type == "all" else perf_type
            if since_ms is not None:
                params["since"] = since_ms
            if until_ms is not None:
                params["until"] = until_ms

            games: list[GameSummary] = []
            url = f"{self.BASE_URL}/games/user/{_quote_user_path(uname)}"
            standard = perf_type in {"all", "blitz", "bullet", "rapid", "classical"}
            # `max` counts exported rows, not completed games. Continue only when a
            # full export was filtered, within the same 5,000-row provider budget.
            remaining = 5000
            overlap: set[str] | None = None
            minimum = 8
            async with httpx.AsyncClient(timeout=90, trust_env=False) as client:
                while True:
                    resp = await self._requests.get(client, url, headers=self._get_headers(), params=params)
                    received = 0
                    last = None
                    tied = 0
                    for line in resp.iter_lines():
                        if not line.strip():
                            continue
                        received += 1
                        raw = provider_object(line)
                        timestamp = raw.get("createdAt")
                        tied = tied + 1 if timestamp == last else 1
                        last = timestamp
                        if provider_field(raw, "status", str) in {"aborted", "created", "started", "noStart"}:
                            continue
                        if standard and raw.get("variant", "standard") != "standard":
                            continue
                        if not raw.get("id") or not isinstance(raw.get("players"), dict):
                            raise httpx.DecodingError("Invalid Lichess export")
                        if overlap and str(raw["id"]) in overlap:
                            continue
                        games.append(self._parse_game(raw, uname, perf_type))
                        if len(games) == fetch_max:
                            return games, False
                    if received < params["max"]:
                        return games, True
                    remaining -= received
                    if remaining <= tied or not isinstance(last, int) or last > params.get("until", last):
                        return games, False
                    # The next inclusive window may reorder games at the boundary.
                    overlap = {game.game_id for game in games}
                    params["until"] = last
                    params["max"] = min(remaining, max(minimum, fetch_max - len(games) + tied))
                    minimum *= 2

        return await self._history.get(cache_key, fetch_max, load, refresh=refresh)

    def _parse_game(self, raw: dict, username_lower: str, perf_type: Optional[str] = None) -> GameSummary:
        players = raw.get("players", {})
        white = players.get("white") if isinstance(players.get("white"), dict) else {}
        black = players.get("black") if isinstance(players.get("black"), dict) else {}

        w_id, w_disp = _side_identity(white)
        b_id, b_disp = _side_identity(black)

        def _matches(uid: str, disp: str) -> bool:
            d = disp.strip().lower() if disp else ""
            return (bool(uid) and uid == username_lower) or (bool(d) and d == username_lower)

        user_is_white = _matches(w_id, w_disp)
        user_is_black = _matches(b_id, b_disp)
        if user_is_white and user_is_black:
            user_is_black = False

        winner = raw.get("winner")  # "white" | "black" | None (draw / abort)
        if winner is None:
            result = GameResult.draw
        elif user_is_white and not user_is_black:
            result = GameResult.win if winner == "white" else GameResult.loss
        elif user_is_black and not user_is_white:
            result = GameResult.win if winner == "black" else GameResult.loss
        else:
            # /games/user/{user} 스트림이지만 파싱 예외 시 무승부로 처리
            logger.warning("Lichess game could not be attributed to a side; defaulting to draw")
            result = GameResult.draw

        opening = provider_field(raw, "opening", dict)
        speed = provider_field(raw, "speed", str) or perf_type or ""
        player = white if user_is_white else black if user_is_black else None

        eco_code = provider_field(opening, "eco", str)
        # Lichess가 제공하는 이름이 우선 (이미 동일 DB 사용)
        # 누락 시 opening_db로 fallback
        opening_name = provider_field(opening, "name", str)
        if not opening_name and eco_code:
            opening_name = opening_db.get_name_by_eco(eco_code)

        played_at = _lichess_ts_to_iso(raw.get("createdAt"))
        pgn_out = provider_field(raw, "pgn", str) or _build_pgn(raw, w_disp, b_disp, played_at)
        move_analysis = provider_field(raw, "analysis", list)

        return GameSummary(
            game_id=str(raw.get("id", "") or ""),
            platform=Platform.lichess,
            white=w_disp,
            black=b_disp,
            result=result,
            time_class=speed,
            opening_eco=eco_code,
            opening_name=opening_name,
            pgn=pgn_out,
            played_at=played_at,
            url=f"https://lichess.org/{raw.get('id', '')}",
            rating_white=provider_field(white, "rating", int),
            rating_black=provider_field(black, "rating", int),
            rated=provider_field(raw, "rated", bool),
            final_fen=provider_field(raw, "lastFen", str),
            rating_change=provider_field(player, "ratingDiff", int),
            accuracy=provider_accuracy(provider_field(player, "analysis", dict), "accuracy"),
            cp_evals=_parse_cp_evals(pgn_out or "") if move_analysis else None,
            move_analysis=move_analysis,
        )
