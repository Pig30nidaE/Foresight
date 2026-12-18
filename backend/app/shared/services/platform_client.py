"""Public chess providers request serial access, including across API routes."""
import asyncio
import math
import time
from collections.abc import Awaitable, Callable
from weakref import WeakValueDictionary

import httpx

from app.models.schemas import GameSummary


class ProviderRateLimitedError(Exception):
    def __init__(self, provider: str, retry_after: int = 60):
        self.retry_after = retry_after
        super().__init__(f"{provider} rate limit. Try again in {retry_after} seconds.")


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
                value = response.headers.get("Retry-After", "")
                seconds = max(60, int(value)) if value.isdecimal() else 60
                self._blocked_until = time.monotonic() + seconds
                raise self.error_type(self.name, seconds)
            response.raise_for_status()
            return response


class GameHistoryCache:
    """Coalesce concurrent history/statistics lookups and reuse larger downloads."""
    def __init__(self):
        self._entries: dict[tuple, tuple[float, int, list[GameSummary], bool]] = {}
        self._locks: WeakValueDictionary[tuple, asyncio.Lock] = WeakValueDictionary()

    async def get(
        self, key: tuple, limit: int, load: Callable[[], Awaitable[tuple[list[GameSummary], bool]]], *, refresh: bool,
    ) -> list[GameSummary]:
        requested_at = time.monotonic()
        lock = self._locks.get(key)
        if lock is None:
            self._locks[key] = lock = asyncio.Lock()
        async with lock:
            now = time.monotonic()
            cached = self._entries.get(key)
            if cached:
                stored, fetched_limit, games, _ = cached
                if now - stored < 45 and fetched_limit >= limit and (not refresh or stored >= requested_at):
                    return games if len(games) <= limit else games[:limit]
            if not refresh and key[1] in {"bullet", "rapid", "blitz", "classical"}:
                aggregate = self._entries.get((key[0], "all", *key[2:]))
                if aggregate and now - aggregate[0] < 45:
                    _, _, games, complete = aggregate
                    matches = [game for game in games if game.time_class == key[1]]
                    if len(matches) >= limit or complete:
                        return matches if len(matches) <= limit else matches[:limit]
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
