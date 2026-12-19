"""
Chess.com Public API 연동 서비스
Docs: https://www.chess.com/news/view/published-data-api
"""
import calendar
import httpx
import re
from urllib.parse import quote
from datetime import datetime, timezone
from typing import List, Optional
from app.core.config import settings
from app.models.schemas import PlayerProfile, GameSummary, GameResult, Platform
from app.shared.services.platform_client import (
    GameHistoryCache, ProviderRequests, provider_accuracy, provider_field, provider_object,
)

# PGN 헤더 추출용 정규식
_RE_ECO         = re.compile(r'\[ECO "([^"]+)"\]')
_RE_OPENING_HDR = re.compile(r'\[Opening "([^"]+)"\]')
_RE_VARIATION_HDR = re.compile(r'\[Variation "([^"]+)"\]')
# CP eval 추출: { [%eval 0.31] } 또는 { [%eval #3] }
_RE_EVAL = re.compile(r'\[%eval\s+([+-]?(?:\d+\.?\d*|#[+-]?\d+))\]')
# chess.com eco URL에서 오프닝 이름 추출용
#  예) https://www.chess.com/openings/Caro-Kann-Defense-Advance-... → "Caro-Kann Defense: Advance"
_RE_ECO_URL = re.compile(r'/openings/([^?#]+)$')

# URL 슬러그 → 정식 오프닝 이름 변환 보조 상수
_POSSESSIVE_MAP: dict[str, str] = {
    "Queens": "Queen's", "Kings": "King's", "Bishops": "Bishop's",
    "Whites": "White's", "Blacks": "Black's", "Knights": "Knight's",
}
# 이 키워드가 등장하면 메인 카테고리의 끝 (콜론 삽입 기준)
_CATEGORY_ENDS = {
    "Defense", "Opening", "Attack", "Gambit", "System", "Game",
    "Reversed", "Indian", "Counter", "Debut",
}


def _unix_to_iso(ts: int) -> str:
    try:
        return datetime.fromtimestamp(ts, tz=timezone.utc).isoformat()
    except (OverflowError, ValueError, OSError) as exc:
        raise httpx.DecodingError("Invalid Chess.com game timestamp") from exc


def _parse_cp_evals(pgn: str) -> Optional[List[Optional[float]]]:
    """PGN에서 %eval 어노테이션을 파싱해 수별 CP 평가 리스트 반환.
    메이트(#N)는 백 유리 시 999.0, 흑 유리 시 -999.0으로 변환.
    eval이 없으면 None 반환."""
    if not pgn:
        return None
    matches = _RE_EVAL.findall(pgn)
    if not matches:
        return None
    result: List[Optional[float]] = []
    for m in matches:
        if m.startswith("#"):
            # #N = 백이 N수 안에 메이트, -#N = 흑이 메이트
            result.append(999.0 if not m.startswith("#-") else -999.0)
        elif m.startswith("-#"):
            result.append(-999.0)
        else:
            try:
                result.append(float(m))
            except ValueError:
                result.append(None)
    return result if result else None


def _opening_name_from_url(eco_url: str) -> str:
    """
    https://www.chess.com/openings/Queens-Pawn-Opening-Chigorin-Variation
    → "Queen's Pawn Opening: Chigorin Variation"

    변환 규칙:
    1. 숫자로 시작하는 세그먼트(수 표기) 이전까지만 취함
    2. 소유격 복원: Queens → Queen's, Kings → King's 등
    3. 메인 카테고리 키워드(Defense/Opening/Gambit 등) 뒤에 콜론 삽입
    """
    m = _RE_ECO_URL.search(eco_url or "")
    if not m:
        return "Unknown"
    slug = m.group(1)
    parts = slug.split("-")
    tokens: list[str] = []
    for p in parts:
        if p and p[0].isdigit():
            break
        tokens.append(p)
    if not tokens:
        return "Unknown"

    # 소유격 복원
    tokens = [_POSSESSIVE_MAP.get(t, t) for t in tokens]

    # 메인 카테고리 끝 위치 탐색 (최초로 나오는 카테고리 키워드 다음을 분기점으로)
    split_idx: Optional[int] = None
    for i, t in enumerate(tokens):
        # 아포스트로피 제거 후 비교 ("Queen's" → "Queens" 복원 전 원본 비교용)
        bare = t.replace("'", "")
        if bare in _CATEGORY_ENDS:
            split_idx = i + 1
            break

    if split_idx and split_idx < len(tokens):
        main    = " ".join(tokens[:split_idx])
        variant = " ".join(tokens[split_idx:])
        return f"{main}: {variant}"
    return " ".join(tokens) or "Unknown"


def _monthly_games(response: httpx.Response) -> list[dict]:
    rows = provider_object(response.content).get("games")
    if not isinstance(rows, list) or not all(
        isinstance(row, dict) and isinstance(row.get("white"), dict) and isinstance(row.get("black"), dict)
        and (row.get("uuid") or row.get("url")) and type(row.get("end_time")) is int
        for row in rows
    ):
        raise httpx.DecodingError("Invalid Chess.com monthly archive")
    return rows


def _first_occurrence(row: dict, seen: set[str]) -> bool:
    game_id = row.get("uuid") or row["url"]
    if not isinstance(game_id, str):
        raise httpx.DecodingError("Invalid Chess.com game ID")
    if game_id in seen:
        return False
    seen.add(game_id)
    return True


class ChessDotComService:
    BASE_URL = settings.CHESSDOTCOM_BASE_URL
    HEADERS = {"User-Agent": "Foresight Chess Analytics App (contact@foresight.dev)"}
    _history = GameHistoryCache()
    _requests = ProviderRequests("Chess.com")

    @staticmethod
    def _client(timeout: int) -> httpx.AsyncClient:
        # Ignore shell/system proxy env vars for public API calls to avoid local proxy misrouting.
        return httpx.AsyncClient(timeout=timeout, follow_redirects=True, trust_env=False)

    async def get_player_profile(self, username: str) -> PlayerProfile:
        """플레이어 기본 프로필 조회"""
        url = f"{self.BASE_URL}/player/{quote(username.lower(), safe='')}"
        async with self._client(timeout=15) as client:
            profile_resp = await self._requests.get(client, url, headers=self.HEADERS)
            profile = provider_object(profile_resp.content)
            if not isinstance(profile.get("username"), str) or not profile["username"]:
                raise httpx.DecodingError("Missing Chess.com username")
            stats_resp = await self._requests.get(client, f"{url}/stats", headers=self.HEADERS)

        stats = provider_object(stats_resp.content)

        def _record_count(key: str) -> Optional[int]:
            """stats[key].record.win + loss + draw = 누적 게임 수"""
            try:
                rec = stats[key]["record"]
                return rec.get("win", 0) + rec.get("loss", 0) + rec.get("draw", 0)
            except (KeyError, TypeError):
                return None

        games_bullet = _record_count("chess_bullet")
        games_blitz  = _record_count("chess_blitz")
        games_rapid  = _record_count("chess_rapid")
        # chess.com 에는 classical 카테고리가 없으므로 None
        tc_counts = {"bullet": games_bullet or 0, "blitz": games_blitz or 0, "rapid": games_rapid or 0}
        preferred = max(tc_counts, key=lambda k: tc_counts[k]) if any(tc_counts.values()) else None

        return PlayerProfile(
            username=profile["username"],
            platform=Platform.chessdotcom,
            rating_rapid=self._extract_rating(stats, "chess_rapid"),
            rating_blitz=self._extract_rating(stats, "chess_blitz"),
            rating_bullet=self._extract_rating(stats, "chess_bullet"),
            rating_classical=None,
            country=(profile.get("country") or "").split("/")[-1],
            avatar_url=profile.get("avatar"),
            joined=str(profile.get("joined", "")),
            games_bullet=games_bullet,
            games_blitz=games_blitz,
            games_rapid=games_rapid,
            games_classical=None,
            preferred_time_class=preferred,
        )

    async def _get_archives(self, username: str) -> dict[tuple[int, int], str]:
        """Index one validated archive per UTC month, independent of provider order."""
        async with self._client(timeout=15) as client:
            resp = await self._requests.get(
                client, f"{self.BASE_URL}/player/{quote(username.lower(), safe='')}/games/archives",
                headers=self.HEADERS,
            )
        archives = provider_object(resp.content).get("archives")
        if not isinstance(archives, list):
            raise httpx.DecodingError("Missing Chess.com archives")
        months = {}
        for url in archives:
            if not isinstance(url, str) or not url.startswith(f"{self.BASE_URL}/player/"):
                raise httpx.DecodingError("Unexpected Chess.com archive origin")
            match = re.search(r"/games/([0-9]{4})/(0[1-9]|1[0-2])\Z", url)
            if not match or match[1] == "0000":
                raise httpx.DecodingError("Invalid Chess.com archive month")
            months[int(match[1]), int(match[2])] = url
        return months

    async def get_player_games(
        self, username: str, year: int, month: int
    ) -> List[GameSummary]:
        """특정 월의 게임 목록 조회"""
        url = f"{self.BASE_URL}/player/{quote(username.lower(), safe='')}/games/{year}/{month:02d}"
        async with self._client(timeout=20) as client:
            resp = await self._requests.get(client, url, headers=self.HEADERS)
        seen: set[str] = set()
        return [self._parse_game(game, username) for game in _monthly_games(resp) if _first_occurrence(game, seen)]

    async def get_recent_games(
        self,
        username: str,
        max_games: int = 100,
        since_ts: Optional[int] = None,   # Unix seconds (inclusive lower bound)
        until_ts: Optional[int] = None,   # Unix seconds (inclusive upper bound)
        time_class: Optional[str] = None,
        *,
        refresh: bool = False,
    ) -> List[GameSummary]:
        """Collect newest standard games first, stopping as soon as the requested limit is met."""
        if time_class == "classical":  # Chess.com has no separate classical pool.
            return []
        if since_ts is not None and until_ts is not None and since_ts > until_ts:
            return []  # A millisecond window may contain no whole second.
        effective_cap = min(max(max_games, 1), 5000)
        cache_key = (username.lower(), time_class, since_ts, until_ts)

        async def load() -> tuple[list[GameSummary], bool]:
            archives = await self._get_archives(username)
            relevant: List[str] = []
            for yr, mo in sorted(archives, reverse=True):
                if until_ts is not None:
                    month_start = int(datetime(yr, mo, 1, tzinfo=timezone.utc).timestamp())
                    if month_start > until_ts:
                        continue
                if since_ts is not None:
                    last_day = calendar.monthrange(yr, mo)[1]
                    month_end = int(datetime(yr, mo, last_day, 23, 59, 59, tzinfo=timezone.utc).timestamp())
                    if month_end < since_ts:
                        break
                relevant.append(archives[yr, mo])
                if since_ts is None and len(relevant) == 36:
                    break
            if not relevant:
                return [], True

            # ── 2. 최신 아카이브부터 순차 수집 (cap 도달 시 즉시 중단) ─────────
            # 기존 구현은 relevant 전체를 모두 가져온 뒤 필터/정렬을 적용해
            # max_games가 작아도 과도한 네트워크 I/O가 발생했습니다.
            games: List[GameSummary] = []
            seen: set[str] = set()
            async with self._client(timeout=20) as client:
                for archive_url in relevant:
                    if len(games) >= effective_cap:
                        break
                    resp = await self._requests.get(client, archive_url, headers=self.HEADERS)
                    monthly = _monthly_games(resp)
                    monthly.sort(key=lambda g: g["end_time"], reverse=True)
                    for raw in monthly:
                        if len(games) >= effective_cap:
                            break
                        end_time = raw.get("end_time", 0)
                        if since_ts is not None and end_time < since_ts:
                            continue
                        if until_ts is not None and end_time > until_ts:
                            continue
                        if raw.get("rules", "chess") != "chess":
                            continue
                        speed = provider_field(raw, "time_class", str)
                        if time_class == "all":
                            if speed not in {"rapid", "blitz", "bullet"}:
                                continue
                        elif time_class and speed != time_class:
                            continue
                        if _first_occurrence(raw, seen):
                            games.append(self._parse_game(raw, username))
            return games, len(games) < effective_cap

        return await self._history.get(cache_key, effective_cap, load, refresh=refresh)

    def _parse_game(self, raw: dict, username: str) -> GameSummary:
        white = raw.get("white", {})
        black = raw.get("black", {})
        white_name = provider_field(white, "username", str) or ""
        black_name = provider_field(black, "username", str) or ""

        player = username.lower()
        side = "white" if white_name.lower() == player else "black" if black_name.lower() == player else None
        result = self._map_result(raw[side].get("result", "")) if side else GameResult.draw

        # ECO 코드: PGN 헤더에서 추출
        pgn = provider_field(raw, "pgn", str) or ""
        eco_match = _RE_ECO.search(pgn)
        eco_code = eco_match.group(1) if eco_match else None

        eco_url = provider_field(raw, "eco", str)

        # 오프닝 이름 결정 (우선순위)
        # 1순위: PGN 헤더 [Opening "..."] + [Variation "..."] — chess.com Review와 동일한 명칭
        # 2순위: chess.com eco URL 슬러그 파싱 (같은 출처, 변형 정보 포함)
        # 3순위: ECO 코드 자체
        # ※ Lichess ECO DB는 chess.com과 명칭 체계가 달라 의도적으로 제외
        pgn_opening_m   = _RE_OPENING_HDR.search(pgn)
        pgn_variation_m = _RE_VARIATION_HDR.search(pgn)
        if pgn_opening_m:
            pgn_name = pgn_opening_m.group(1)
            if pgn_variation_m:
                pgn_name = f"{pgn_name}: {pgn_variation_m.group(1)}"
            opening_name: Optional[str] = pgn_name
        elif eco_url:
            url_name = _opening_name_from_url(eco_url)
            opening_name = url_name if url_name != "Unknown" else eco_code
        else:
            opening_name = eco_code

        return GameSummary(
            game_id=raw.get("uuid") or raw["url"],
            platform=Platform.chessdotcom,
            white=white_name,
            black=black_name,
            result=result,
            time_class=provider_field(raw, "time_class", str) or "",
            opening_eco=eco_code,
            opening_name=opening_name,
            pgn=pgn if pgn else None,
            played_at=_unix_to_iso(raw.get("end_time")),
            url=provider_field(raw, "url", str),
            rating_white=provider_field(white, "rating", int),
            rating_black=provider_field(black, "rating", int),
            rated=provider_field(raw, "rated", bool),
            final_fen=provider_field(raw, "fen", str),
            accuracy=provider_accuracy(provider_field(raw, "accuracies", dict), side) if side else None,
            cp_evals=_parse_cp_evals(pgn),
        )

    def _map_result(self, result_str: str) -> GameResult:

        if result_str == "win":
            return GameResult.win
        if result_str in ("checkmated", "resigned", "timeout", "abandoned", "lose"):
            return GameResult.loss
        return GameResult.draw

    def _extract_rating(self, stats: dict, key: str) -> Optional[int]:
        try:
            return stats[key]["last"]["rating"]
        except (KeyError, TypeError):
            return None
