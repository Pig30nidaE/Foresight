"""Public chess providers request serial access, including across API routes."""
import asyncio
import json
import math
import re
import time
from collections.abc import Awaitable, Callable
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from itertools import islice
from typing import TypeVar
from weakref import WeakValueDictionary

import httpx

from app.models.schemas import GameSummary

_T = TypeVar("_T")


def _finite_number(text: str) -> float:
    value = float(text)
    if not math.isfinite(value):
        raise ValueError("Non-finite provider number")
    return value


_PROVIDER_JSON = json.JSONDecoder(parse_float=_finite_number, parse_constant=_finite_number)
_INVALID_TEXT = re.compile(r"[\x00\ud800-\udfff]")


def _check_escaped_text(value: object) -> None:
    if isinstance(value, str):
        if _INVALID_TEXT.search(value):
            raise ValueError("Provider text is not storable")
    elif isinstance(value, dict):
        for key, child in value.items():
            _check_escaped_text(key)
            _check_escaped_text(child)
    elif isinstance(value, list):
        for child in value:
            _check_escaped_text(child)


def provider_object(payload: bytes) -> dict:
    """Reject damaged UTF-8 before signing a PGN or caching an entire export."""
    try:
        text = payload.decode("utf-8")
        data = _PROVIDER_JSON.decode(text)
        # Strict UTF-8 and JSON disallow raw surrogates and NUL. Only Unicode
        # escapes can introduce them, including inside nested move annotations.
        if "\\u" in text:
            _check_escaped_text(data)
    except (ValueError, RecursionError) as exc:
        raise httpx.DecodingError("Invalid provider JSON") from exc
    if not isinstance(data, dict) or data.get("error"):
        raise httpx.DecodingError("Expected a provider object")
    return data


def provider_field(row: dict | None, key: str, kind: type[_T]) -> _T | None:
    """An absent optional field is normal; the wrong JSON type is a bad export."""
    value = row.get(key) if row is not None else None
    if value is not None and type(value) is not kind:  # bool is not a JSON integer
        raise httpx.DecodingError(f"Invalid provider field: {key}")
    return value


def provider_count(row: dict | None, key: str) -> int | None:
    value = provider_field(row, key, int)
    if value is not None and value < 0:
        raise httpx.DecodingError("Invalid game count")
    return value


def provider_accuracy(row: dict | None, key: str) -> float | None:
    value = row.get(key) if row is not None else None
    if value is not None and (type(value) not in (int, float) or not 0 <= value <= 100):
        raise httpx.DecodingError("Invalid accuracy")
    return value


class ProviderRateLimitedError(Exception):
    def __init__(self, provider: str, retry_after: int = 60):
        self.retry_after = retry_after
        super().__init__(f"{provider} rate limit. Try again in {retry_after} seconds.")


def _cooldown(value: str) -> int:
    """Retry-After permits either seconds or an HTTP date. Keep the provider's one-minute floor."""
    try:
        if value.isdecimal():
            seconds = int(value)
            # A delta must represent a real retry date, just like an HTTP date.
            datetime.fromtimestamp(time.time() + seconds, tz=timezone.utc)
        else:
            retry_at = parsedate_to_datetime(value)
            if retry_at.tzinfo is None:
                return 60
            seconds = math.ceil(retry_at.timestamp() - time.time())
    except (TypeError, ValueError, OverflowError, OSError):
        return 60
    return max(60, seconds)


class ProviderRequests:
    def __init__(self, name: str, error_type: type[ProviderRateLimitedError] = ProviderRateLimitedError):
        self.name = name
        self.error_type = error_type
        self._lock = asyncio.Lock()
        self._blocked_until = 0.0

    async def get(self, client: httpx.AsyncClient, url: str, **kwargs) -> httpx.Response:
        async with self._lock:
            remaining = self._blocked_until - time.monotonic()
            if remaining > 0:
                raise self.error_type(self.name, math.ceil(remaining))
            response = await client.get(url, **kwargs)
            if response.status_code == 429:
                # Don't sleep through the browser timeout or let other requests retry immediately.
                seconds = _cooldown(response.headers.get("Retry-After", "").strip())
                self._blocked_until = time.monotonic() + seconds
                raise self.error_type(self.name, seconds)
            response.raise_for_status()
            return response


class GameHistoryCache:
    """Coalesce concurrent history/statistics lookups and reuse larger downloads."""
    def __init__(self):
        self._entries: dict[tuple, tuple[float, int, list[GameSummary], bool]] = {}
        self._locks: WeakValueDictionary[str, asyncio.Lock] = WeakValueDictionary()

    async def get(
        self, key: tuple, limit: int, load: Callable[[], Awaitable[tuple[list[GameSummary], bool]]], *, refresh: bool,
    ) -> list[GameSummary]:
        requested_at = time.monotonic()
        # A refresh invalidates every speed and date range for this player. An
        # older multi-month fetch must not repopulate any of them afterwards.
        player = key[0]
        lock = self._locks.get(player)
        if lock is None:
            self._locks[player] = lock = asyncio.Lock()
        async with lock:
            now = time.monotonic()
            cached = self._entries.get(key)
            if cached:
                stored, fetched_limit, games, complete = cached
                if now - stored < 45 and (complete or fetched_limit >= limit) and (not refresh or stored >= requested_at):
                    return games if len(games) <= limit else games[:limit]
            if not refresh and key[1] in {"bullet", "rapid", "blitz", "classical"}:
                aggregate = self._entries.get((key[0], "all", *key[2:]))
                if aggregate and now - aggregate[0] < 45:
                    _, _, games, complete = aggregate
                    matches = list(islice((game for game in games if game.time_class == key[1]), limit))
                    if len(matches) == limit or complete:
                        return matches
            games, complete = await load()
            # Bound both the lifetime and the amount of retained PGN data. A refresh
            # invalidates every tab for this player, not the other players' statistics.
            expired = time.monotonic() - 45
            for other, (stored, _, _, _) in tuple(self._entries.items()):
                if stored < expired or (refresh and other[0] == key[0]):
                    del self._entries[other]
            self._entries.pop(key, None)
            size = sum(len(entry[2]) for entry in self._entries.values()) + len(games)
            while self._entries and (size > 8000 or len(self._entries) >= 64):
                size -= len(self._entries.pop(next(iter(self._entries)))[2])
            self._entries[key] = (time.monotonic(), limit, games, complete)
            return games
