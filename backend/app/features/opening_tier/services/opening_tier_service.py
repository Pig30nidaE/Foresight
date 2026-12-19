"""
오프닝 티어 산정 서비스
=======================
Arena 운영자 수집은 직전 달의 카탈로그 포지션을 집계하여 인기 30개를 발행합니다.
별도의 티어 API는 명시적 요청이 있을 때만 해당 레이팅·속도의 통계를 조회합니다.

탐색 전략:
    1. OPENINGS_CATALOG의 각 오프닝에 대해 python-chess로 FEN을 생성
    2. asyncio.Semaphore로 동시 요청 수를 제한하며 병렬 API 호출
    3. 카탈로그 탐색으로 오프닝별 통계를 수집
    4. 충분하지 않으면 BFS 폴백으로 보완

CSV/JSON 내보내기:
    export_to_csv() / export_to_json_bytes() 로 bytes 반환 → 파일 다운로드용
"""
from __future__ import annotations

import asyncio
import csv
import io
import json
import logging
import math
import re
import statistics
import time
from collections import deque
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Any, Dict, List, Optional, Tuple

import chess
import httpx

from app.core.config import settings
from app.features.arena import opening_pool
from app.features.opening_tier.openings_catalog import OPENINGS_CATALOG, OpeningEntry
from app.models.schemas import OpeningTierEntry, RatingBracket, Tier
from app.shared.services.platform_client import ProviderRateLimitedError, ProviderRequests

logger = logging.getLogger(__name__)

# ── 오프닝 영문→한글 이름 매핑 (검색용) ─────────────────────────────
OPENING_NAME_KO: Dict[str, str] = {
    "Nimzo-Larsen Attack": "님조 라센 어택",
    "Bird's Opening": "버드 오프닝",
    "Reti Opening": "레티 오프닝",
    "English Opening": "잉글리시 오프닝",
    "English: 1...e5": "잉글리시: 1...e5",
    "English: Symmetrical": "잉글리시: 대칭형",
    "Indian Defense": "인디안 디펜스",
    "Indian: London System": "인디안: 런던 시스템",
    "Budapest Gambit": "부다페스트 갬빗",
    "Benko Gambit": "벤코 갬빗",
    "Dutch Defense": "더치 디펜스",
    "King's Pawn Game": "킹스 폰 게임",
    "Scandinavian Defense": "스칸디나비안 디펜스",
    "Alekhine's Defense": "알레킨 디펜스",
    "Modern Defense": "모던 디펜스",
    "Pirc Defense": "피르츠 디펜스",
    "Caro-Kann Defense": "카로칸 디펜스",
    "Caro-Kann: Advance": "카로칸: 전진 변형",
    "Caro-Kann: Exchange": "카로칸: 교환 변형",
    "Caro-Kann: Main Line": "카로칸: 메인 라인",
    "Sicilian Defense": "시실리안 디펜스",
    "Sicilian: Closed": "시실리안: 클로즈드",
    "Sicilian: Old Sicilian": "시실리안: 올드 시실리안",
    "Sicilian: 2.Nf3 e6": "시실리안: 2.Nf3 e6",
    "Sicilian: 2.Nf3 d6": "시실리안: 2.Nf3 d6",
    "Sicilian: Dragon": "시실리안: 드래곤",
    "Sicilian: Scheveningen": "시실리안: 셰베닝겐",
    "Sicilian: Najdorf": "시실리안: 나이도르프",
    "French Defense": "프렌치 디펜스",
    "French: Exchange": "프렌치: 교환 변형",
    "French: Advance": "프렌치: 전진 변형",
    "French: Classical": "프렌치: 클래시컬",
    "French: Winawer": "프렌치: 비나베르",
    "King's Pawn: 1.e4 e5": "킹스 폰: 1.e4 e5",
    "Bishop's Opening": "비숍 오프닝",
    "Vienna Game": "비엔나 게임",
    "King's Gambit": "킹스 갬빗",
    "King's Knight Opening": "킹스 나이트 오프닝",
    "Philidor Defense": "필리도르 디펜스",
    "Petrov's Defense": "페트로프 디펜스",
    "Scotch Game": "스카치 게임",
    "Scotch: Main Line": "스카치: 메인 라인",
    "Three Knights Game": "쓰리 나이트 게임",
    "Four Knights Game": "포 나이트 게임",
    "Italian Game": "이탈리안 게임",
    "Evans Gambit": "에반스 갬빗",
    "Two Knights Defense": "투 나이트 디펜스",
    "Ruy Lopez": "루이 로페즈",
    "Ruy Lopez: Berlin Defense": "루이 로페즈: 베를린 디펜스",
    "Ruy Lopez: Morphy Defense": "루이 로페즈: 모피 디펜스",
    "Ruy Lopez: Open Variation": "루이 로페즈: 오픈 변형",
    "Ruy Lopez: Closed": "루이 로페즈: 클로즈드",
    "Queen's Pawn Game": "퀸스 폰 게임",
    "London System": "런던 시스템",
    "Colle System": "콜레 시스템",
    "Queen's Gambit": "퀸스 갬빗",
    "Slav Defense": "슬라브 디펜스",
    "Queen's Gambit Accepted": "퀸스 갬빗 억셉티드",
    "Queen's Gambit Declined": "퀸스 갬빗 디클라인드",
    "Tarrasch Defense": "타라쉬 디펜스",
    "QGD: 4.Nf3": "퀸스 갬빗 디클라인드: 4.Nf3",
    "Semi-Slav Defense": "세미슬라브 디펜스",
    "QGD: 4.Bg5": "퀸스 갬빗 디클라인드: 4.Bg5",
    "Grunfeld Defense": "그린펠드 디펜스",
    "Grunfeld: Exchange": "그린펠드: 교환 변형",
    "Catalan Opening": "카탈란 오프닝",
    "Queen's Indian Defense": "퀸스 인디안 디펜스",
    "Bogo-Indian Defense": "보고 인디안 디펜스",
    "Nimzo-Indian Defense": "님조 인디안 디펜스",
    "King's Indian Defense": "킹스 인디안 디펜스",
    "KID: Samisch Variation": "킹스 인디안: 제미쉬 변형",
    "KID: Classical": "킹스 인디안: 클래시컬",
    "Starting Position": "시작 포지션",
}


def _get_name_ko(name: str) -> str:
    """영문 오프닝 이름에 매칭되는 한글 이름 반환. 없으면 빈 문자열."""
    if name in OPENING_NAME_KO:
        return OPENING_NAME_KO[name]
    base = name.split(":")[0].strip()
    if base in OPENING_NAME_KO:
        return OPENING_NAME_KO[base]
    return ""


# ── Lichess Explorer 설정 ────────────────────────────────────────────
EXPLORER_URL = "https://explorer.lichess.org/lichess"
_EXPLORER = ProviderRequests("Lichess Explorer")
TOP_N_MOVES = 5
MIN_GAMES = 30
MAX_OPENINGS_DISPLAY = 100
REQUEST_DELAY = 0.5          # BFS 단건 요청 간격 (초)
CATALOG_REQUEST_DELAY = 0.3  # 카탈로그 병렬 요청 슬롯 내 딜레이 (초)
MAX_CONCURRENT = 3           # 동시 API 요청 최대 수
MAX_DEPTH = 10
MAX_NODES = 200
MIN_CATALOG_RESULTS = MAX_OPENINGS_DISPLAY  # 100개 미만이면 BFS 폴백

# ── 티어 점수 가중치 ───────────────────────────────────────────────
SCORING_PRIOR = 600    # 베이지안 평활화 강도
WIN_WEIGHT    = 0.5    # 승률 성분(상대적 퍼포먼스) 가중치
POP_WEIGHT    = 0.5    # 인기도(로그 정규화 게임 수) 가중치
PICK_RATE_THRESHOLD = 0.02  # 픽률 2% 이상이면 인기도 가산점 최대 적용
MIN_PICK_RATE = 0.01        # 1% 미만 변형은 검색 시에만 노출하는 마이너로 분류
MIN_TIER_DEPTH = 2     # 최소 수(half-move) — 너무 얕은 항목만 제외
POP_DEPTH_TARGET = 5   # 이 depth 이상이면 인기도 패널티 없음

# ── 레이팅 구간 (노출 버킷 5개) ─────────────────────────────────────
RATING_BRACKETS = [1000, 1400, 1800, 2200, 2500]

# 사용자 표시 라벨: 집계에 포함되는 실제 Lichess bucket을 함께 표기
_BRACKET_DISPLAY: Dict[int, str] = {
    1000: "1000,1200",
    1400: "1400,1600",
    1800: "1800,2000",
    2200: "2200",
    2500: "2500",
}

# Lichess Explorer에서 1000점 이상인 rating bucket을 사용합니다.
# 노출 버킷은 그룹 키(1000/1400/1800/2200/2500)로 축소하고,
# 각 키별로 실제 조회 대상 bucket을 매핑해 전달합니다.
_LICHESS_RATINGS_PARAMS: Dict[int, List[int]] = {
    1000: [1000, 1200],
    1400: [1400, 1600],
    1800: [1800, 2000],
    2200: [2200],
    2500: [2500],
}

SPEED_MAP: Dict[str, str] = {
    "bullet":    "bullet",
    "blitz":     "blitz",
    "rapid":     "rapid",
    "classical": "classical",
}

CACHE_DIR = settings.opening_tier_cache_dir
_LATEST_CACHE_PATH = CACHE_DIR / "opening_tier_latest.json"
_MONTH_FALLBACK_STEPS = 12
_SUPABASE_CACHE_OBJECT_KEY = "system/opening_tier_latest.json"


def _date_str(d: date) -> str:
    return d.strftime("%Y-%m-%d")


def _compute_date_range() -> Tuple[str, str]:
    """기준 시점에서 '전달 1일~말일' 구간을 반환합니다."""
    today = datetime.now(UTC).date()
    first_day_this_month = today.replace(day=1)
    last_day_prev_month = first_day_this_month - timedelta(days=1)
    first_day_prev_month = last_day_prev_month.replace(day=1)
    return _date_str(first_day_prev_month), _date_str(last_day_prev_month)


def _to_explorer_month(value: str) -> str:
    """YYYY-MM-DD 또는 YYYY-MM을 Explorer 호환 YYYY-MM으로 정규화."""
    t = value.strip()
    if len(t) >= 7:
        return t[:7]
    return t


def _prev_month(ym: str) -> str:
    year = int(ym[:4])
    month = int(ym[5:7])
    if month == 1:
        return f"{year - 1:04d}-12"
    return f"{year:04d}-{month - 1:02d}"


def _explorer_headers() -> dict[str, str]:
    headers = {
        "Accept": "application/json",
        "User-Agent": settings.LICHESS_USER_AGENT.strip() or f"{settings.PROJECT_NAME}/1.0 (lichess opening explorer)",
    }
    if settings.LICHESS_API_TOKEN:
        headers["Authorization"] = f"Bearer {settings.LICHESS_API_TOKEN}"
    return headers


def _write_snapshot(path: Path, body: bytes) -> None:
    """Never expose a partial snapshot or clobber the previous one on failure."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = NamedTemporaryFile(dir=path.parent, delete=False)
    try:
        with tmp:
            tmp.write(body)
        Path(tmp.name).replace(path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def _playable_catalog() -> dict[str, OpeningEntry]:
    positions = {}
    for entry in OPENINGS_CATALOG:
        board = chess.Board()
        for uci in entry["moves"]:
            if not board.push_uci(uci):
                raise ValueError(f"Invalid opening move: {uci}")
        epd = board.epd()
        if epd not in positions and opening_pool.has_continuation(entry["moves"]):
            positions[epd] = entry
    return positions


def _explorer_total(data: dict) -> int:
    if not isinstance(data, dict):
        raise ValueError("Missing Explorer result")
    total = 0
    for key in ("white", "draws", "black"):
        count = data.get(key)
        if type(count) is not int or not 0 <= count <= 2**63 - 1:
            raise ValueError("Invalid Explorer game counts")
        total += count
    return total


def _check_opening(identity: dict) -> None:
    if not isinstance(identity, dict):
        raise ValueError("Invalid Explorer opening")
    eco, name = identity.get("eco"), identity.get("name")
    if (
        not isinstance(eco, str) or not re.fullmatch(r"[A-E][0-9]{2}", eco)
        or not isinstance(name, str) or not name.strip() or "\x00" in name
    ):
        raise ValueError("Invalid Explorer opening identity")


def _popularity_record(entry: OpeningEntry, data: dict) -> dict:
    total = _explorer_total(data)
    # Explorer can report a null opening for an unnamed position.
    identity = data.get("opening")
    if identity is None:
        identity = entry
    _check_opening(identity)
    return {"eco": identity["eco"], "name": identity["name"], "moves": entry["moves"], "games": total}


async def collect_popular_openings() -> dict:
    """Operator job only. Complete one exact month before replacing Arena's ranks.

    Explorer aggregates all disjoint rating/speed groups in a single request
    per distinct position. Never mix in older months, all-time counts or BFS
    positions from the tier endpoint, even if the requested month is empty.
    """
    since, until = _compute_date_range()
    params = {
        "ratings": ",".join(str(value) for group in _LICHESS_RATINGS_PARAMS.values() for value in group),
        "speeds": ",".join(SPEED_MAP.values()),
        "since": _to_explorer_month(since),
        "until": _to_explorer_month(until),
        "moves": 0,
        "topGames": 0,
        "recentGames": 0,
    }
    headers = _explorer_headers()
    records = []
    try:
        positions = _playable_catalog()
        if len(positions) < 30:
            raise ValueError("Fewer than 30 playable catalog positions")
        async with httpx.AsyncClient(timeout=10.0) as client:
            for epd, entry in positions.items():
                await asyncio.sleep(CATALOG_REQUEST_DELAY)
                response = await _EXPLORER.get(client, EXPLORER_URL, params={**params, "fen": epd}, headers=headers)
                record = _popularity_record(entry, response.json())
                if record["games"] >= MIN_GAMES:
                    records.append(record)
        if len(records) < 30:
            raise ValueError("Fewer than 30 openings with sufficient games for the requested month")
        records.sort(key=lambda row: (-row["games"], row["eco"], row["name"], row["moves"]))
        snapshot = {"since": since, "until": until, "openings": records[:30]}
        _write_snapshot(opening_pool.PUBLISHED_PATH, json.dumps(snapshot, ensure_ascii=False).encode("utf-8"))
    except (httpx.HTTPError, ProviderRateLimitedError, OSError, ValueError, KeyError, TypeError) as exc:
        raise RuntimeError(f"Opening collection failed: {exc}") from exc
    return {"since": since, "until": until, "count": len(snapshot["openings"])}


@dataclass
class _OpeningNode:
    eco: str
    name: str
    opening_side: str
    white_wins: int
    draws: int
    black_wins: int
    depth: int
    moves: Optional[List[str]] = None


_WHITE_OPENING_RANGES: List[Tuple[str, int, int]] = [
    ("A", 0, 3),
    ("A", 4, 9),
    ("A", 10, 39),
    ("A", 45, 46),
    ("C", 20, 24),
    ("C", 25, 29),
    ("C", 30, 39),
    ("C", 44, 49),
    ("C", 50, 54),
    ("C", 60, 99),
    ("D", 0, 5),
    ("E", 0, 9),
]

_BLACK_OPENING_RANGES: List[Tuple[str, int, int]] = [
    ("A", 40, 44),
    ("A", 47, 49),
    ("A", 50, 79),
    ("A", 80, 99),
    ("B", 0, 5),
    ("B", 6, 9),
    ("B", 10, 19),
    ("B", 20, 99),
    ("C", 0, 19),
    ("C", 40, 43),
    ("C", 55, 59),
    ("D", 6, 9),
    ("D", 10, 19),
    ("D", 20, 29),
    ("D", 30, 69),
    ("D", 70, 99),
    ("E", 10, 19),
    ("E", 20, 59),
    ("E", 60, 99),
]


def _infer_opening_side_by_eco(eco: str, _name: str, moves: Optional[List[str]], depth: int) -> str:
    """ECO 코드 대역 기반으로 오프닝 기준 색상 추론.

    우선순위:
      1) WHITE 대역 매칭
      2) BLACK 대역 매칭
      3) 폴백: parity (대역 외 코드 안전 처리)
    """
    code = (eco or "").strip().upper()
    if len(code) >= 3 and code[0].isalpha() and code[1:3].isdigit():
        letter = code[0]
        num = int(code[1:3])
        for l, lo, hi in _WHITE_OPENING_RANGES:
            if letter == l and lo <= num <= hi:
                return "white"
        for l, lo, hi in _BLACK_OPENING_RANGES:
            if letter == l and lo <= num <= hi:
                return "black"

    ply = len(moves) if moves else max(depth, 0)
    return "white" if ply % 2 == 1 else "black"


# 기존 티어 데이터는 호환되는 버전만 읽습니다. Arena의 랭킹과는 별개입니다.
CACHE_LOGIC_VERSION = 10


def _display_label(bracket_key: int) -> str:
    """실제 Lichess bucket 표시 라벨 반환."""
    return _BRACKET_DISPLAY[bracket_key]


def _opening_key(eco: str, name: str) -> str:
    """ECO 단일 키 병합을 피하기 위해 ECO+이름을 고유 키로 사용합니다."""
    return f"{eco}|{name}"


class OpeningTierService:
    def __init__(self) -> None:
        self._tier_cache: dict[str, list[dict]] = {}
        self._window = ("", "")
        self._cache_stamp = ""
        self._local_checked = False
        self._fetch_lock = asyncio.Lock()
        self._failed_at: dict[tuple[int, str], float] = {}
        self._opening_fetch_memo: dict[str, dict] = {}
        self._disable_date_filter_for_fallback = False

    @staticmethod
    def _supabase_cache_config() -> Optional[Tuple[str, str, str]]:
        supabase_url = (settings.SUPABASE_URL or "").strip().rstrip("/")
        service_key = (settings.SUPABASE_SERVICE_ROLE_KEY or "").strip()
        bucket = (settings.SUPABASE_STORAGE_BUCKET or "avatars").strip()
        if not supabase_url or not service_key or not bucket:
            return None
        return supabase_url, service_key, bucket

    async def _load_cache_payload_from_supabase(self) -> Optional[Dict[str, Any]]:
        cfg = self._supabase_cache_config()
        if cfg is None:
            return None
        supabase_url, service_key, bucket = cfg
        object_url = f"{supabase_url}/storage/v1/object/{bucket}/{_SUPABASE_CACHE_OBJECT_KEY}"
        headers = {
            "Authorization": f"Bearer {service_key}",
            "apikey": service_key,
        }
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.get(object_url, headers=headers)
            if resp.status_code == 404:
                return None
            resp.raise_for_status()
            return resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            logger.warning("Opening tier cache load from Supabase failed: %s", type(exc).__name__)
            return None

    async def _persist_cache_payload_to_supabase(self, body: bytes) -> None:
        cfg = self._supabase_cache_config()
        if cfg is None:
            return
        supabase_url, service_key, bucket = cfg
        object_url = f"{supabase_url}/storage/v1/object/{bucket}/{_SUPABASE_CACHE_OBJECT_KEY}"
        headers = {
            "Authorization": f"Bearer {service_key}",
            "apikey": service_key,
            "Content-Type": "application/json",
            "x-upsert": "true",
        }
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                resp = await client.post(object_url, content=body, headers=headers)
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            logger.warning("Opening tier cache persist to Supabase skipped: %s", type(exc).__name__)

    def _restore_cache(self, raw: dict | None) -> bool:
        if not isinstance(raw, dict) or raw.get("logic_version") != CACHE_LOGIC_VERSION:
            return False
        items = raw.get("items")
        if not isinstance(items, dict) or not items:
            return False
        # Never install a partially valid file. Both local and remote caches
        # feed the public JSON and CSV serializers without further conversion.
        try:
            start = date.fromisoformat(raw["since"])
            end = date.fromisoformat(raw["until"])
            stamp = date.fromisoformat(raw["stamp"])
            if start != end.replace(day=1) or (end + timedelta(days=1)).day != 1 or stamp <= end:
                return False
            for key, rows in items.items():
                rating, speed, color = key.split("|")
                if (rating not in map(str, RATING_BRACKETS) or speed not in SPEED_MAP
                        or color not in ("white", "black") or not isinstance(rows, list)):
                    return False
                seen = set()
                for row in rows:
                    entry = OpeningTierEntry.model_validate(row)
                    identity = _opening_key(entry.eco, entry.name)
                    if identity in seen or entry.total_games != entry.white_wins + entry.draws + entry.black_wins:
                        return False
                    seen.add(identity)
        except (KeyError, ValueError, TypeError, OverflowError):
            return False
        self._tier_cache = items
        self._window = raw["since"], raw["until"]
        self._cache_stamp = raw["stamp"]
        return True

    def _load_local_cache(self) -> None:
        self._local_checked = True
        try:
            with _LATEST_CACHE_PATH.open(encoding="utf-8") as source:
                self._restore_cache(json.load(source))
        except FileNotFoundError:
            return
        except (OSError, ValueError) as exc:
            logger.warning("Opening tier local cache read failed: %s", exc)

    def _save_local_cache(self) -> bytes:
        since, until = self._window
        payload = {
            "logic_version": CACHE_LOGIC_VERSION,
            "stamp": self._cache_stamp,
            "since": since,
            "until": until,
            "items": self._tier_cache,
        }
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        try:
            _write_snapshot(_LATEST_CACHE_PATH, body)
        except OSError as exc:
            logger.warning("Opening tier local cache persist skipped: %s", exc)
        return body

    async def _collect_tiers(self, rating: int, speed: str, window: tuple[str, str]) -> None:
        # Both colors use the same observations. Keep temporary Explorer responses
        # only for this request's catalog/BFS pass, including on cancellation.
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                openings = await self._fetch_openings(rating, speed, client=client, since=window[0], until=window[1])
        finally:
            self._opening_fetch_memo.clear()
            self._disable_date_filter_for_fallback = False
        items = {f"{rating}|{speed}|{side}": self._assign_tiers(openings, side) for side in ("white", "black")}
        if not any(items.values()):
            raise RuntimeError("No usable openings in this collection")
        if self._window != window:
            self._tier_cache.clear()
            self._window = window
        self._tier_cache.update(items)
        self._cache_stamp = _date_str(datetime.now(UTC).date())
        body = self._save_local_cache()
        await self._persist_cache_payload_to_supabase(body)

    async def get_opening_tiers(
        self, rating: int, speed: str, color: str, *, allow_fetch_if_missing: bool = False
    ) -> Tuple[List[Dict[str, Any]], str, str]:
        """Cache-only by default. Explicit requests may fetch one rating/speed pair."""
        if not self._local_checked:
            self._load_local_cache()
        key = f"{rating}|{speed}|{color}"
        if allow_fetch_if_missing:
            window = _compute_date_range()
            if self._window != window or key not in self._tier_cache:
                requested_at = time.monotonic()
                pair = (rating, speed)
                async with self._fetch_lock:
                    # A scan produces both colors. Share a failed scan with its
                    # waiters too, but allow a new request to retry immediately.
                    if self._failed_at.get(pair, -1) >= requested_at:
                        raise RuntimeError("Opening collection failed")
                    if not self._tier_cache and self._restore_cache(await self._load_cache_payload_from_supabase()):
                        self._save_local_cache()
                    window = _compute_date_range()
                    if self._window != window or key not in self._tier_cache:
                        try:
                            await self._collect_tiers(rating, speed, window)
                        except RuntimeError:
                            self._failed_at[pair] = time.monotonic()
                            raise
                        self._failed_at.pop(pair, None)
        if key not in self._tier_cache:
            raise RuntimeError("warming")
        since, until = self._window
        return self._tier_cache[key], f"{since} ~ {until}", self._cache_stamp

    def get_bracket_labels(self, speed: str) -> List[RatingBracket]:  # noqa: ARG002
        """레이팅 구간 목록 반환 (Chess.com 기준 라벨)."""
        result = []
        for bracket_key in RATING_BRACKETS:
            label = _display_label(bracket_key)
            result.append(
                RatingBracket(
                    lichess_rating=bracket_key,
                    chesscom_rating=bracket_key,
                    label_lichess=label,
                    label_chesscom=label,
                )
            )
        return result

    # ── 내보내기 ──────────────────────────────────────────────────────

    def export_to_csv(
        self,
        openings_data: List[Dict[str, Any]],
        rating: int,
        speed: str,
        color: str,
    ) -> bytes:
        """오프닝 티어 데이터를 CSV bytes로 반환."""
        if not openings_data:
            return b""
        fieldnames = [
            "eco", "name", "tier",
            "white_wins", "draws", "black_wins", "total_games",
            "win_rate", "draw_rate", "tier_score",
        ]
        buf = io.StringIO()
        buf.write(
            f"# rating={rating} speed={speed} color={color} "
            f"generated={datetime.now(UTC).isoformat().replace('+00:00', 'Z')}\n"
        )
        writer = csv.DictWriter(buf, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in openings_data:
            # Spreadsheet applications evaluate formulas even inside quoted
            # cells. Protect provider text in CSV only, without mutating JSON.
            name = row["name"]
            if name.startswith(("\t", "\n", "\r")) or name.lstrip().startswith(("=", "+", "-", "@")):
                row = {**row, "name": "'" + name}
            writer.writerow(row)
        return buf.getvalue().encode("utf-8")

    def export_to_json_bytes(
        self,
        openings_data: List[Dict[str, Any]],
        rating: int,
        speed: str,
        color: str,
    ) -> bytes:
        """오프닝 티어 데이터를 JSON bytes로 반환."""
        payload = {
            "rating": rating,
            "speed": speed,
            "color": color,
            "total_openings": len(openings_data),
            "generated_at": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
            "openings": openings_data,
        }
        return json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8")

    async def _fetch_openings(
        self, rating: int, speed: str, *, client: httpx.AsyncClient,
        since: str, until: str, min_games: int = MIN_GAMES,
    ) -> Dict[str, "_OpeningNode"]:
        # 1. 카탈로그 기반 병렬 탐색 (Primary)
        openings = await self._catalog_explore(client, rating, speed, since, until, min_games=min_games)

        # 2. BFS 폴백 (카탈로그 결과 부족 시)
        if len(openings) < MIN_CATALOG_RESULTS:
            logger.warning(
                "Catalog returned %d entries for rating=%s speed=%s, falling back to BFS",
                len(openings), rating, speed,
            )
            bfs_openings = await self._bfs_explore(client, rating, speed, since, until, min_games=min_games)
            for key, node in bfs_openings.items():
                if key not in openings or node.depth > openings[key].depth:
                    openings[key] = node
        return openings

    # ─────────────────────────────────────────────────
    # 카탈로그 기반 병렬 탐색 (Primary)
    # ─────────────────────────────────────────────────

    async def _catalog_explore(
        self, client: httpx.AsyncClient, rating: int, speed: str, since: str, until: str, *, min_games: int = MIN_GAMES
    ) -> Dict[str, "_OpeningNode"]:
        """OPENINGS_CATALOG 기반 FEN 생성 후 Lichess Explorer 병렬 조회.

        asyncio.Semaphore(MAX_CONCURRENT)로 동시 요청 수를 제한하며
        하나라도 조회에 실패하면 나머지를 중단하고 이전 집계를 유지합니다.
        """
        semaphore = asyncio.Semaphore(MAX_CONCURRENT)

        async def fetch_one(
            entry: OpeningEntry,
        ) -> Optional[Tuple[str, "_OpeningNode"]]:
            # python-chess로 UCI 수 목록 → FEN 생성
            board = chess.Board()
            depth = len(entry["moves"])
            try:
                for uci in entry["moves"]:
                    board.push(chess.Move.from_uci(uci))
            except Exception as exc:
                logger.warning(
                    "Catalog FEN generation failed eco=%s: %s", entry["eco"], exc
                )
                return None

            fen = board.fen()

            async with semaphore:
                await asyncio.sleep(CATALOG_REQUEST_DELAY)
                data = await self._fetch_position(client, fen, rating, speed, since, until)

            # Lichess opening 정보 우선, 없으면 카탈로그 메타 사용
            opening_info = data.get("opening") or {}
            eco = opening_info.get("eco") or entry["eco"]
            name = opening_info.get("name") or entry["name"]

            white_wins = data.get("white", 0)
            draws = data.get("draws", 0)
            black_wins = data.get("black", 0)
            total = white_wins + draws + black_wins

            if total < min_games:
                return None

            return (
                _opening_key(eco, name),
                _OpeningNode(
                    eco=eco,
                    name=name,
                    # 색 분류는 응답 이름(Attack/Defense 규칙) + 예외 ECO 하드코딩을 우선 적용합니다.
                    opening_side=_infer_opening_side_by_eco(eco, name, entry["moves"], depth),
                    white_wins=white_wins,
                    draws=draws,
                    black_wins=black_wins,
                    depth=depth,
                    moves=entry["moves"],
                ),
            )

        try:
            async with asyncio.TaskGroup() as group:
                tasks = [group.create_task(fetch_one(entry)) for entry in OPENINGS_CATALOG]
        except* RuntimeError as exc:
            raise RuntimeError("Explorer catalog unavailable") from exc

        openings: Dict[str, _OpeningNode] = {}
        for task in tasks:
            result = task.result()
            if result is None:
                continue
            key, node = result
            # 동일 ECO+이름 조합에서는 더 깊은(구체적인) 변형 우선
            if key not in openings or node.depth > openings[key].depth:
                openings[key] = node

        logger.info(
            "Catalog explore done: %d openings (rating=%s speed=%s)",
            len(openings), rating, speed,
        )
        return openings

    # ─────────────────────────────────────────────────
    # BFS 탐색 (Fallback)
    # ─────────────────────────────────────────────────

    async def _bfs_explore(
        self, client: httpx.AsyncClient, rating: int, speed: str, since: str, until: str, *, min_games: int = MIN_GAMES
    ) -> Dict[str, "_OpeningNode"]:
        """Lichess Explorer API를 BFS로 탐색 (카탈로그 부족 시 폴백)."""
        board = chess.Board()
        queue: deque[Tuple[chess.Board, int]] = deque([(board, 0)])
        visited: set[str] = set()
        openings: Dict[str, "_OpeningNode"] = {}
        node_count = 0

        while queue and node_count < MAX_NODES:
            current_board, depth = queue.popleft()

            fen = current_board.fen()
            fen_key = " ".join(fen.split()[:4])
            if fen_key in visited or depth > MAX_DEPTH:
                continue
            visited.add(fen_key)

            await asyncio.sleep(REQUEST_DELAY)
            data = await self._fetch_position(client, fen, rating, speed, since, until)
            node_count += 1

            opening_info = data.get("opening")
            if opening_info:
                eco = opening_info.get("eco", "")
                name = opening_info.get("name", "")
                if eco and name:
                    white_wins = data.get("white", 0)
                    draws = data.get("draws", 0)
                    black_wins = data.get("black", 0)
                    total = white_wins + draws + black_wins
                    if total >= min_games:
                        key = _opening_key(eco, name)
                        if key not in openings or depth > openings[key].depth:
                            openings[key] = _OpeningNode(
                                eco=eco,
                                name=name,
                                opening_side=_infer_opening_side_by_eco(eco, name, None, depth),
                                white_wins=white_wins,
                                draws=draws,
                                black_wins=black_wins,
                                depth=depth,
                            )

            if depth < MAX_DEPTH:
                moves = data.get("moves", [])
                moves.sort(
                    key=lambda m: (
                        m.get("white", 0) + m.get("draws", 0) + m.get("black", 0)
                    ),
                    reverse=True,
                )
                for move_data in moves[:TOP_N_MOVES]:
                    total = (
                        move_data.get("white", 0)
                        + move_data.get("draws", 0)
                        + move_data.get("black", 0)
                    )
                    if total < min_games:
                        continue
                    uci = move_data.get("uci", "")
                    if not uci:
                        continue
                    try:
                        move = current_board.parse_uci(uci)
                    except ValueError:
                        continue
                    if not move:  # A null move isn't a legal continuation.
                        continue
                    new_board = current_board.copy(stack=False)
                    new_board.push(move)
                    queue.append((new_board, depth + 1))

        return openings

    # ─────────────────────────────────────────────────
    # Lichess Explorer API 단건 호출
    # ─────────────────────────────────────────────────

    async def _fetch_position(
        self, client: httpx.AsyncClient, fen: str, rating: int, speed: str, since: str, until: str
    ) -> Dict[str, Any]:
        """레이팅 구간에 해당하는 Lichess bucket ID들을 단일 요청으로 전송합니다.

        Lichess Explorer API의 ratings 파라미터는 쉼표로 구분된 단일 문자열이어야 합니다.
        예: ratings=1200,1400  (NO brackets, NO repeated params)
        """
        lichess_ids = _LICHESS_RATINGS_PARAMS.get(rating, [rating])
        ratings_str = ",".join(str(r) for r in lichess_ids)
        return await self._fetch_single(client, fen, ratings_str, speed, since, until)

    async def _fetch_single(
        self, client: httpx.AsyncClient, fen: str, ratings_str: str, speed: str, since: str, until: str
    ) -> Dict[str, Any]:
        """Lichess Explorer API 단건 호출.

        Lichess lila-openingexplorer 소스 확인:
          ratings: StringWithSeparator<CommaSeparator, RatingGroup>
          speeds:  StringWithSeparator<CommaSeparator, Speed>
        → 배열 파라미터(ratings[], speeds[]) 아닌 쉼표 구분 단일 문자열로 전달해야 합니다.
        예: ratings=1200,1400&speeds=blitz
        """
        speed_val = SPEED_MAP.get(speed, speed)
        since_month = _to_explorer_month(since)
        until_month = _to_explorer_month(until)
        current_month = datetime.now(UTC).strftime("%Y-%m")
        # Lichess Explorer 는 현재 진행 중인 월에서 불안정/오류가 발생할 수 있어
        # 지난 달까지만 고정합니다.
        if until_month >= current_month:
            until_month = _prev_month(current_month)
        if since_month > until_month:
            since_month = until_month
        # 쉼표 구분 단일 파라미터 (NO [] brackets)
        base_params = [
            ("fen", fen),
            ("ratings", ratings_str),
            ("speeds", speed_val),
            ("moves", TOP_N_MOVES),
            ("topGames", 0),
            ("recentGames", 0),
        ]
        
        async def _do_fetch(month_window: Optional[Tuple[str, str]]) -> Dict[str, Any]:
            params = list(base_params)
            if month_window is not None:
                s_month, u_month = month_window
                params.extend([("since", s_month), ("until", u_month)])
            else:
                s_month, u_month = "all", "all"
            
            memo_key = f"{fen}|{ratings_str}|{speed_val}|{s_month}|{u_month}"
            if memo_key in self._opening_fetch_memo:
                return self._opening_fetch_memo[memo_key]
                
            try:
                for attempt in range(3):
                    try:
                        resp = await _EXPLORER.get(client, EXPLORER_URL, params=params, headers=_explorer_headers())
                        break
                    except httpx.TransportError:
                        if attempt == 2:
                            raise
                        await asyncio.sleep(0.35 * (attempt + 1))
                data = resp.json()
                _explorer_total(data)
                if data.get("opening") is not None:
                    _check_opening(data["opening"])
                moves = data.get("moves", [])
                if not isinstance(moves, list):
                    raise ValueError("Invalid Explorer moves")
                for move in moves:
                    _explorer_total(move)
                    if not isinstance(move.get("uci"), str):
                        raise ValueError("Invalid Explorer continuation")
            except (httpx.HTTPError, ProviderRateLimitedError, ValueError) as err:
                # An unavailable month is not a zero-game month. Do not retry
                # it as all-time or publish a ranking with missing positions.
                logger.warning("Explorer lookup failed for %s %s: %s", ratings_str, speed_val, type(err).__name__)
                raise RuntimeError("Explorer data unavailable") from err
            self._opening_fetch_memo[memo_key] = data
            return data

        if not self._disable_date_filter_for_fallback:
            probe_since, probe_until = since_month, until_month
            for _ in range(_MONTH_FALLBACK_STEPS + 1):
                data = await _do_fetch((probe_since, probe_until))
                if data["white"] or data["draws"] or data["black"]:
                    return data
                # 0건이면 이전 월로 이동하여 재탐색
                probe_since = _prev_month(probe_since)
                probe_until = _prev_month(probe_until)

            if fen == "rnbqkbnr/pppppppp/8/8/8/8/PPPPPPPP/RNBQKBNR w KQkq - 0 1":
                logger.info("fetch_single root fen month-window returned 0 games repeatedly; disable date-filtered probing.")
                self._disable_date_filter_for_fallback = True

        logger.info("fetch_single fen='%s' month-window lookup empty; fallback to all-time.", fen)
        return await _do_fetch(None)

    # ─────────────────────────────────────────────────
    # 티어 배정 (Z-score 기반)
    # ─────────────────────────────────────────────────

    @staticmethod
    def _remove_parent_entries(
        openings: Dict[str, "_OpeningNode"],
    ) -> Dict[str, "_OpeningNode"]:
        """moves 시퀀스가 다른 항목의 prefix인 부모 항목을 제거합니다.

        체스 오프닝에서 포지션 A의 moves 가 포지션 B moves 의 앞부분이면,
        A는 B를 포함하는 슈퍼셋이므로 게임 수가 이중 계산됩니다.

        예시:
          D06 'Queen's Gambit'  moves=[d4,d5,c4]       ← D20·D30의 prefix → 제거
          D20 'QGA'             moves=[d4,d5,c4,dxc4]  ← 독립 유지
          D30 'QGD'             moves=[d4,d5,c4,e6]    ← 독립 유지
          (QGA ≠ QGD: 서로 다른 수순이므로 별개 항목으로 취급)

          C60 'Ruy Lopez'       moves=[e4,e5,Nf3,Nc6,Bb5]        ← C65의 prefix → 제거
          C65 'Berlin Defense'  moves=[..., Nf6]                  ← 독립 유지
        """
        move_seqs = {
            eco: tuple(node.moves) if node.moves else ()
            for eco, node in openings.items()
        }

        def is_prefix_of_another(eco: str, seq: tuple) -> bool:
            if not seq:
                return False
            for other_eco, other_seq in move_seqs.items():
                if other_eco != eco and len(other_seq) > len(seq) and other_seq[: len(seq)] == seq:
                    return True
            return False

        return {
            eco: node
            for eco, node in openings.items()
            if not is_prefix_of_another(eco, move_seqs[eco])
        }

    def _assign_tiers(
        self, openings: Dict[str, _OpeningNode], color: str
    ) -> List[Dict[str, Any]]:
        if not openings:
            return []

        openings = self._remove_parent_entries(openings)

        # 요청 색상과 오프닝 기준 색상이 일치하는 항목만 유지
        openings = {
            eco: node
            for eco, node in openings.items()
            if node.opening_side == color
        }
        if not openings:
            return []

        # 0단계: 너무 얕은(범용) 포지션 제거 — 1.e4처럼 모든 게임을 포함하는 항목 배제
        openings = {
            eco: node
            for eco, node in openings.items()
            if node.depth >= MIN_TIER_DEPTH
        }
        if not openings:
            return []

        # 1단계: 인기도 정규화용 전체 최댓값 + 전체 게임 합산
        max_total = max(
            (n.white_wins + n.draws + n.black_wins for n in openings.values()),
            default=1,
        )
        max_total = max(max_total, 1)

        # 1b: 전체 게임 수 합산 (픽률 계산용)
        total_all_games = sum(
            n.white_wins + n.draws + n.black_wins
            for n in openings.values()
        )
        total_all_games = max(total_all_games, 1)

        # 1c: 색깔 평균 승률 (픽률 가중 평균) — relative performance 기준점
        total_all_wins = 0.0
        for node in openings.values():
            tot = node.white_wins + node.draws + node.black_wins
            if tot == 0:
                continue
            if color == "white":
                total_all_wins += node.white_wins + 0.5 * node.draws
            else:
                total_all_wins += node.black_wins + 0.5 * node.draws
        avg_win_rate = total_all_wins / total_all_games

        # 2단계: 복합 점수 계산
        # score = WIN_WEIGHT × (오프닝 승률 - 색깔 평균 승률)
        #       + POP_WEIGHT × log 인기도 × 픽률 보정
        scored: List[Tuple[str, float, _OpeningNode, bool]] = []
        for eco, node in openings.items():
            total = node.white_wins + node.draws + node.black_wins
            if total == 0:
                continue
            if color == "white":
                win_component = node.white_wins + 0.5 * node.draws
            else:
                win_component = node.black_wins + 0.5 * node.draws

            # 베이지안 평활화된 승률: 게임 수 적을수록 50%로 수렴
            smoothed_win = (win_component + SCORING_PRIOR * 0.5) / (total + SCORING_PRIOR)

            # 상대적 퍼포먼스: 이 오프닝이 평균 대비 얼마나 더 이기는가
            relative_perf = smoothed_win - avg_win_rate

            # 로그 인기도 × 깊이 보정: 얕은 오프닝일수록 인기도 패널티
            depth_factor = min(node.depth / POP_DEPTH_TARGET, 1.0)
            pop_score = (math.log1p(total) / math.log1p(max_total)) * depth_factor

            # 픽률 가중치: 전체의 2% 이상이면 최대, 미만이면 비례 감점
            pick_rate = total / total_all_games
            is_minor = pick_rate < MIN_PICK_RATE
            pick_bonus = 1.0 if pick_rate >= PICK_RATE_THRESHOLD else (pick_rate / PICK_RATE_THRESHOLD)

            score = WIN_WEIGHT * relative_perf + POP_WEIGHT * pop_score * pick_bonus
            scored.append((eco, score, node, is_minor))

        if not scored:
            return []

        values = [s[1] for s in scored]
        mean = statistics.mean(values)
        stdev = statistics.stdev(values) if len(values) > 1 else 1.0
        # Tier.S의 절대 z-임계값이 데이터 분포에 따라 너무 빡빡해질 때가 있어,
        # 점수(tier_score) 상위 비율을 S로 우선 배정해 S 출현 빈도를 높입니다.
        # (하드코딩 숫자 3~4가 아니라 "비율"로 범위를 늘립니다.)
        top_s_ratio = 0.065  # ~60개면 S가 대략 3~4개 수준
        n = len(scored)
        top_s_count = max(1, int(round(n * top_s_ratio)))

        scored_sorted = sorted(scored, key=lambda x: x[1], reverse=True)
        top_s_ecos = {eco for eco, _, _, _ in scored_sorted[:top_s_count]}

        result: List[Dict[str, Any]] = []
        for eco, score, node, is_minor in scored:
            z = (score - mean) / stdev if stdev > 0 else 0.0
            total = node.white_wins + node.draws + node.black_wins
            win_rate = (node.white_wins if color == "white" else node.black_wins) / total
            draw_rate = node.draws / total

            if eco in top_s_ecos:
                tier = Tier.S
            else:
                # S 제외하고 나머지 티어만 기존 z-range 기준으로 매핑
                if z >= 0.6:
                    tier = Tier.A
                elif z >= -0.6:
                    tier = Tier.B
                elif z >= -1.258:
                    tier = Tier.C
                else:
                    tier = Tier.D

            result.append(
                {
                    "eco": node.eco,
                    "name": node.name,
                    "name_ko": _get_name_ko(node.name),
                    "tier": tier.value,
                    "white_wins": node.white_wins,
                    "draws": node.draws,
                    "black_wins": node.black_wins,
                    "total_games": total,
                    "win_rate": round(win_rate, 4),
                    "draw_rate": round(draw_rate, 4),
                    "tier_score": round(score, 4),
                    "moves": node.moves,
                    "is_minor": is_minor,
                }
            )

        result.sort(key=lambda x: x["tier_score"], reverse=True)
        return result

    @staticmethod
    def _normalize_search_text(text: Any) -> str:
        """검색 비교를 위해 문자열을 소문자/구두점 제거 형태로 정규화합니다."""
        s = str(text or "").lower().strip()
        # 영문/숫자/한글을 제외한 문자는 공백으로 치환 후 공백 제거
        s = re.sub(r"[^0-9a-zA-Z가-힣]+", " ", s)
        return "".join(s.split())

    @staticmethod
    def filter_openings(
        openings: List[Dict[str, Any]],
        q: str | None = None,
    ) -> List[Dict[str, Any]]:
        query_raw = (q or "").strip()
        query_norm = OpeningTierService._normalize_search_text(query_raw)
        if not query_norm:
            return openings

        query_tokens = [t for t in query_raw.lower().split() if t]
        query_tokens_norm = [
            OpeningTierService._normalize_search_text(t) for t in query_tokens
        ]
        query_tokens_norm = [t for t in query_tokens_norm if t]

        def _matches(row: Dict[str, Any]) -> bool:
            fields = [
                str(row.get("name", "")),
                str(row.get("eco", "")),
                str(row.get("name_ko", "")),
            ]
            row_raw_joined = " ".join(fields).lower()
            row_norm_joined = OpeningTierService._normalize_search_text(" ".join(fields))

            # 기본: 정규화된 포함 검색
            if query_norm in row_norm_joined:
                return True

            # 다중 단어 검색은 각 토큰이 포함되면 매치 (순서 무관)
            if query_tokens_norm and all(tok in row_norm_joined for tok in query_tokens_norm):
                return True

            # 정규화 전 원문에도 포함 검색을 한 번 더 시도
            return query_raw.lower() in row_raw_joined

        return [
            row
            for row in openings
            if _matches(row)
        ]

    @staticmethod
    def _z_to_tier(z: float) -> Tier:
        if z >= 1.258:   # 상위 ~3.6% → 60개 기준 약 2개
            return Tier.S
        if z >= 0.6:   # 상위 ~27%까지
            return Tier.A
        if z >= -0.6:  # 중간 ~45%
            return Tier.B
        if z >= -1.258:  # 하위권
            return Tier.C
        return Tier.D
