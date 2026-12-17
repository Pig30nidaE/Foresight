"""Shared provider result, limits, and sanitized stream utilities."""
import json
import re
import time
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

_timing = ContextVar("arena_provider_timing", default=None)


@contextmanager
def capture_timing():
    """Capture elapsed request milestones in the current async context."""
    values = {}
    token = _timing.set((time.monotonic(), values))
    try:
        yield values
    finally:
        _timing.reset(token)


def timing_enabled():
    return _timing.get() is not None


def mark_timing(name, *, when=None):
    capture = _timing.get()
    if capture is not None:
        started, values = capture
        if name not in values:
            values[name] = int(((time.monotonic() if when is None else when) - started) * 1000)


REQUEST_TIMEOUT_SECONDS = 300
_PRICING = {
    ("openai", "gpt-6.2-astra"): (8, .4, 40),
    ("openai", "gpt-6.2-sol"): (2, .1, 10),
    ("openai", "gpt-6.1-terra"): (1, .05, 5),
    ("openai", "gpt-6-luna"): (.1, .01, .5),
    ("groq", "openai/gpt-oss-120b"): (.33, .17, .71),
    ("vercel", "nvidia/nemotron-3.5-lightning-free"): (0, 0, 0),
    ("lg", "k-exaone"): (0, 0, 0),
    ("meta", "muse-wonder-1.0"): (4, .2, 20),
    ("meta", "muse-spark-1.3"): (1.25, .15, 4.25),
    ("meta", "muse-spark-1.2"): (1.25, .15, 4.25),
    ("meta", "muse-spark-1.1"): (1.25, .15, 4.25),
    ("meta", "muse-ember-1.1"): (.07, .002, .35),
    # DeepSeek on Ollama is left out: its price changes with the time of day.
    ("ollama", "kimi-k3.1-pro"): (2, .2, 10),
    ("ollama", "glm-5.4"): (1.4, .26, 4.4),
}


def normalize_usage(result, provider, model):
    inputs, outputs = result.get("input_tokens"), result.get("output_tokens")
    reasoning = result.get("reasoning_tokens")
    if (type(reasoning) is int and type(outputs) is int and reasoning > outputs):
        result["reasoning_tokens"] = None
    prices = _PRICING.get((provider, model))
    cached = result.get("cached_input_tokens")
    if cached is None and prices == (0, 0, 0):
        cached = 0
    written = result.get("cache_write_input_tokens", 0)
    if (prices is not None and type(inputs) is int and type(outputs) is int
            and type(cached) is int and type(written) is int
            and 0 <= cached and 0 <= written and cached + written <= inputs and outputs >= 0):
        input_price, cached_price, output_price = prices
        result["estimated_cost_usd"] = ((inputs - cached - written) * input_price
                                        + cached * cached_price + written * input_price * 1.25
                                        + outputs * output_price) / 1_000_000
    return result


def usage(completed, model, provider="openai"):
    raw = completed.get("usage") or {}
    result = {"input_tokens": raw.get("input_tokens"), "output_tokens": raw.get("output_tokens"),
              "reasoning_tokens": (raw.get("output_tokens_details") or {}).get("reasoning_tokens")}
    details = raw.get("input_tokens_details") or {}
    for source, target in (("cached_tokens", "cached_input_tokens"),
                           ("cache_write_tokens", "cache_write_input_tokens")):
        value = details.get(source)
        if type(value) is int and value >= 0:
            result[target] = value
    return normalize_usage(result, provider, model)


class ProviderInterrupted(Exception):
    """The provider did not produce a complete, usable response."""

    def __init__(self, reason, *, stop_details=None, detail=None):
        super().__init__(reason)
        # Why, for the public match log: a status, code or exception name, never provider text.
        self.detail = detail
        self.stop_details = stop_details


class OutputBudgetExceeded(ProviderInterrupted):
    def __init__(self, response, model, latency_ms, *, normalized_usage=None):
        super().__init__("provider_output_limit")
        self.usage = usage(response, model) if normalized_usage is None else normalized_usage
        self.version = response.get("model") or model
        self.latency_ms = latency_ms


@dataclass(frozen=True)
class ProviderResult:
    text: str
    latency_ms: int
    usage: dict
    version: str


def parse_sse_event(raw):
    try:
        event = json.loads(raw)
    except json.JSONDecodeError:
        if raw:
            mark_timing("first_event_ms")
        raise
    if not isinstance(event, dict) or event.get("type") not in ("ping", "keepalive"):
        mark_timing("first_event_ms")
    return event


async def events(response):
    """Read SSE data records, never treating a truncated record as complete."""
    lines = []
    async for line in response.aiter_lines():
        if not line:
            if lines:
                raw = "\n".join(lines)
                lines.clear()
                if raw != "[DONE]":
                    yield parse_sse_event(raw)
        elif line.startswith("data:"):
            lines.append(line[5:].lstrip(" "))


def error_code(error):
    """A short machine code from a provider's error object; its message may hold private text."""
    if isinstance(error, dict):
        for key in ("code", "type", "status"):
            value = error.get(key)
            if type(value) is int or isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.-]{1,60}", value):
                return f"error_{value}"
    return "error_event"


def check_status(response):
    if response.status_code < 300:
        return
    reason = {401: "provider_auth", 402: "provider_quota", 403: "provider_unavailable", 404: "provider_unavailable",
              429: "provider_rate_limit"}.get(response.status_code, "provider_stream_interrupted")
    raise ProviderInterrupted(reason, detail=f"http_{response.status_code}")
