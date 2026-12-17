"""Worker-scoped connections and provider-specific capacity reservations."""
import asyncio
from contextlib import asynccontextmanager
from contextvars import ContextVar
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import re
import time

import httpx

from .common import ProviderInterrupted, REQUEST_TIMEOUT_SECONDS

_current = ContextVar("arena_provider_session", default=None)
_reservation = ContextVar("arena_provider_reservation", default=None)
_MAX_WAIT_SECONDS = 30


def _duration(value):
    if not value:
        return None
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    parts = re.findall(r"(\d+(?:\.\d+)?)(ms|s|m|h)", value.lower())
    if parts and "".join(number + unit for number, unit in parts) == value.lower():
        return sum(float(number) * {"ms": .001, "s": 1, "m": 60, "h": 3600}[unit]
                   for number, unit in parts)
    try:
        date = parsedate_to_datetime(value)
        return max(0.0, (date - datetime.now(timezone.utc)).total_seconds())
    except (TypeError, ValueError, OverflowError):
        return None


class _Capacity:
    def __init__(self, provider):
        self.provider = provider
        # Gemini sends its headers only with the first output and reports no
        # remaining quota, so admitting one at a time would serialize thinking.
        self.lock = asyncio.Semaphore(3 if provider == "google" else 1)
        self.cooldown = 0.0
        self.limits = {}


class _Session:
    def __init__(self, client):
        self.client = client
        self.providers = {}


@asynccontextmanager
async def worker_session():
    async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS, follow_redirects=False) as client:
        token = _current.set(_Session(client))
        try:
            yield
        finally:
            _current.reset(token)


@asynccontextmanager
async def client_session():
    session = _current.get()
    if session is not None:
        yield session.client
    else:
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS, follow_redirects=False) as client:
            yield client


async def wait_for_capacity(configuration, input_tokens):
    session = _current.get()
    if session is None or configuration is None:
        return
    provider = configuration.get("provider")
    if not isinstance(provider, str):
        return
    state = session.providers.get(provider)
    if state is None:
        state = session.providers[provider] = _Capacity(provider)
    # Serialize admission, not generation. The next request must see these
    # response headers before it can consume capacity on the same account.
    await state.lock.acquire()
    try:
        now = time.monotonic()
        delay = max(0.0, state.cooldown - now)
        for key, (remaining, reset_at, daily) in list(state.limits.items()):
            kind, _ = key
            needed = 1 if kind == "requests" else input_tokens
            if now >= reset_at:
                del state.limits[key]
            elif daily:
                if remaining == 0:
                    raise ProviderInterrupted("provider_quota")
            elif remaining < needed:
                delay = max(delay, reset_at - now)
        if delay > _MAX_WAIT_SECONDS:
            raise ProviderInterrupted("provider_rate_limit")
        if delay:
            await asyncio.sleep(delay)
        _reservation.set(state)
    except BaseException:
        state.lock.release()
        raise


def release_capacity():
    state = _reservation.get()
    if state is not None:
        _reservation.set(None)
        state.lock.release()


def observe_response(response):
    state = _reservation.get()
    if state is None:
        return
    now = time.monotonic()
    headers = response.headers
    for kind in ("requests", "tokens"):
        for suffix in ("", "-day"):
            remaining = headers.get(f"x-ratelimit-remaining-{kind}{suffix}")
            reset = _duration(headers.get(f"x-ratelimit-reset-{kind}{suffix}"))
            try:
                remaining = int(remaining)
            except (TypeError, ValueError):
                continue
            if remaining >= 0 and reset is not None:
                daily = suffix == "-day" or (state.provider == "groq" and kind == "requests")
                state.limits[(kind, suffix)] = (remaining, now + reset, daily)
    if headers.get("x-second-rate-limit-remaining") == "0":
        state.cooldown = max(state.cooldown, now + 1)
    if response.status_code == 429:
        delay = _duration(headers.get("retry-after")) or 0
        milliseconds = _duration(headers.get("retry-after-ms")) or 0
        state.cooldown = max(state.cooldown, now + max(delay, milliseconds / 1000))
    release_capacity()
