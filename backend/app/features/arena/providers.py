"""Stateless provider calls for arena games.

Only documented public reasoning summaries are forwarded; private reasoning items
and their metadata are deliberately ignored.
"""

import asyncio
from dataclasses import dataclass
import json
import os
import time
from typing import Awaitable, Callable

import httpx


# Both budgets include reasoning tokens. A larger allowance is not a request
# to generate more text: the model still returns just one UCI move.
MAX_OUTPUT_TOKENS = 8192
RECOVERY_OUTPUT_TOKENS = 16384
REQUEST_TIMEOUT_SECONDS = 300
LIVE_MODELS = ("gpt-6.1-terra", "gpt-6-luna")
OPT_IN_MODELS = ("gpt-6.2-sol", "gpt-6.2-astra")
FUTURE_MODELS = (
    "claude-fable-5-2", "claude-opus-5-5", "claude-sonnet-5-5",
    "claude-haiku-5-5", "gemini-4-carbon", "gemini-4-neon",
    "gemini-4-hydrogen", "gemini-3.8-flash", "qwen3.8-max",
    "MiniMax-M3.1-Flash",
)
NO_MEDIUM_MODELS = ("k-exaone", "glm-5.3-flash")

_PRICING = {
    "gpt-6.1-terra": (1.0, 0.05, 5.0),
    "gpt-6-luna": (0.1, 0.01, 0.5),
}


def _failure_reason(code):
    return {
        "invalid_api_key": "provider_auth",
        "authentication_error": "provider_auth",
        "model_not_found": "provider_unavailable",
        "permission_denied": "provider_unavailable",
        "insufficient_quota": "provider_quota",
        "rate_limit_exceeded": "provider_rate_limit",
        "max_output_tokens": "provider_output_limit",
    }.get(code, "provider_stream_interrupted")


def _usage(completed, model):
    raw = completed.get("usage") or {}
    details = raw.get("output_tokens_details") or {}
    usage = {"input_tokens": raw.get("input_tokens"),
             "output_tokens": raw.get("output_tokens"),
             "reasoning_tokens": details.get("reasoning_tokens")}
    cached = (raw.get("input_tokens_details") or {}).get("cached_tokens")
    input_tokens, output_tokens = usage["input_tokens"], usage["output_tokens"]
    if (model in _PRICING and type(input_tokens) is int and type(output_tokens) is int
            and type(cached) is int and 0 <= cached <= input_tokens and output_tokens >= 0):
        input_price, cached_price, output_price = _PRICING[model]
        usage["estimated_cost_usd"] = (
            (input_tokens - cached) * input_price + cached * cached_price
            + output_tokens * output_price
        ) / 1_000_000
    return usage


class ProviderInterrupted(Exception):
    """The provider did not produce a complete, usable response."""


class OutputBudgetExceeded(ProviderInterrupted):
    """An explicitly terminated (not ambiguous/in-flight) Responses request."""

    def __init__(self, response, model, latency_ms):
        super().__init__("provider_output_limit")
        self.usage = _usage(response, model)
        self.version = response.get("model") or model
        self.latency_ms = latency_ms


@dataclass(frozen=True)
class ProviderResult:
    text: str
    latency_ms: int
    usage: dict
    version: str


def model_catalog() -> list[dict]:
    configured = bool(os.getenv("OPENAI_API_KEY", "").strip())
    allowed = {name.strip() for name in os.getenv("OPENAI_ARENA_MODEL_ALLOWLIST", "").split(",")}
    catalog = []
    for model in LIVE_MODELS + OPT_IN_MODELS:
        reason = None
        if not configured:
            reason = "OPENAI_API_KEY is not configured"
        elif model in OPT_IN_MODELS and model not in allowed:
            reason = "Requires explicit operator allowlist opt-in"
        catalog.append({"id": model, "enabled": reason is None, "reason": reason})
    catalog.extend({"id": model, "enabled": False, "reason": "Provider adapter and capability/access verification unavailable"}
                   for model in FUTURE_MODELS)
    catalog.extend({"id": model, "enabled": False, "reason": "Native medium reasoning effort unavailable"}
                   for model in NO_MEDIUM_MODELS)
    return catalog

class _PublicSummaries:
    """Reconcile public summary parts without mixing them with reasoning content."""

    def __init__(self, emit):
        self.emit = emit
        self.parts = {}
        self.item_indices = {}
        self.last_emitted = None
        self.sequences = set()
        self.counts = {
            "summary_delta_events": 0,
            "summary_done_parts": 0,
            "summary_final_parts": 0,
            "summary_emitted_chars": 0,
        }
        self.done_parts = set()
        self.final_parts = set()

    def index(self, event):
        index = event.get("output_index")
        item_id = event.get("item_id")
        item = event.get("item") or {}
        item_id = item_id or item.get("id")
        if type(index) is int:
            if item_id:
                self.item_indices[item_id] = index
            return index
        return self.item_indices.get(item_id, 0)

    def part(self, key):
        return self.parts.setdefault(key, {"text": "", "emitted": 0, "done": False})

    def reconcile(self, key, text, *, done=False, final=False):
        if not isinstance(text, str):
            return
        part = self.part(key)
        # Snapshots are cumulative; never append a second copy or replace
        # already-published text with a conflicting revision.
        if text.startswith(part["text"]):
            part["text"] = text
        if done:
            part["done"] = True
            if text:
                self.done_parts.add(key)
        if final and text:
            self.final_parts.add(key)

    def item(self, index, item, *, done=False, final=False):
        if not isinstance(item, dict) or item.get("type") != "reasoning":
            return
        if item.get("id"):
            self.item_indices[item["id"]] = index
        for number, summary in enumerate(item.get("summary") or []):
            if isinstance(summary, dict) and summary.get("type") == "summary_text":
                self.reconcile((index, number), summary.get("text"), done=done, final=final)

    async def flush(self, *, final=False):
        for key in sorted(self.parts):
            part = self.parts[key]
            # A later part waits until the preceding part is complete, so
            # a late cumulative snapshot cannot interleave their text.
            if self.last_emitted is not None and key < self.last_emitted:
                continue
            text = part["text"][part["emitted"]:]
            if text:
                if self.last_emitted is not None and key != self.last_emitted:
                    text = "\n\n" + text
                await self.emit(text)
                self.counts["summary_emitted_chars"] += len(text)
                part["emitted"] = len(part["text"])
                self.last_emitted = key
            if not final and not part["done"]:
                break

    async def event(self, event):
        sequence = event.get("sequence_number")
        if type(sequence) is int:
            if sequence in self.sequences:
                return
            self.sequences.add(sequence)
        kind = event.get("type")
        index = self.index(event)
        number = event.get("summary_index", 0)
        if type(number) is not int:
            return
        key = (index, number)
        if kind == "response.reasoning_summary_text.delta":
            text = event.get("delta")
            if isinstance(text, str) and text:
                self.counts["summary_delta_events"] += 1
                part = self.part(key)
                if not part["done"]:
                    part["text"] += text
        elif kind == "response.reasoning_summary_text.done":
            self.reconcile(key, event.get("text"), done=True)
        elif kind in ("response.reasoning_summary_part.added", "response.reasoning_summary_part.done"):
            part = event.get("part") or {}
            if isinstance(part, dict) and part.get("type") == "summary_text":
                self.reconcile(key, part.get("text"), done=kind.endswith(".done"))
        elif kind in ("response.output_item.added", "response.output_item.done"):
            self.item(index, event.get("item"), done=kind.endswith(".done"))
        else:
            return
        await self.flush()

    async def snapshot(self, response):
        for index, item in enumerate(response.get("output") or []):
            self.item(index, item, final=True)
        await self.flush(final=True)
        self.counts["summary_done_parts"] = len(self.done_parts)
        self.counts["summary_final_parts"] = len(self.final_parts)


async def request_move(
    model: str, prompt: str, on_summary: Callable[[str], Awaitable[None]],
    *, max_output_tokens: int = MAX_OUTPUT_TOKENS,
    total_timeout: float | None = REQUEST_TIMEOUT_SECONDS,
) -> ProviderResult:
    """Make one independent Responses API request, with no tools or state."""
    key = os.getenv("OPENAI_API_KEY", "").strip()
    if not any(entry["id"] == model and entry["enabled"] for entry in model_catalog()):
        raise ProviderInterrupted("provider_unavailable")
    payload = {
        "model": model,
        "input": prompt,
        "reasoning": {"effort": "medium", "summary": "auto"},
        "max_output_tokens": max_output_tokens,
        "service_tier": "default",
        "store": False,
        "stream": True,
    }
    started = time.monotonic()
    completed = None
    summaries = _PublicSummaries(on_summary)
    try:
        async with asyncio.timeout(total_timeout):
            async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT_SECONDS) as client:
                async with client.stream(
                    "POST", "https://api.openai.com/v1/responses",
                    headers={"Authorization": f"Bearer {key}"}, json=payload,
                ) as response:
                    if response.status_code >= 400:
                        if response.status_code == 401:
                            reason = "provider_auth"
                        elif response.status_code in (403, 404):
                            reason = "provider_unavailable"
                        elif response.status_code == 429:
                            reason = "provider_rate_limit"
                            try:
                                error = json.loads(await response.aread()).get("error") or {}
                                if error.get("code") == "insufficient_quota":
                                    reason = "provider_quota"
                            except (ValueError, AttributeError):
                                pass
                        else:
                            reason = "provider_stream_interrupted"
                        raise ProviderInterrupted(reason)
                    data_lines = []
                    async for line in response.aiter_lines():
                        if line == "":
                            if not data_lines:
                                continue
                            raw = "\n".join(data_lines)
                            data_lines.clear()
                            if raw == "[DONE]":
                                continue
                            event = json.loads(raw)
                            kind = event.get("type")
                            if kind == "response.completed":
                                completed = event.get("response")
                                break
                            elif kind == "response.incomplete":
                                incomplete = event.get("response") or {}
                                details = incomplete.get("incomplete_details") or {}
                                if details.get("reason") == "max_output_tokens":
                                    await summaries.snapshot(incomplete)
                                    exc = OutputBudgetExceeded(incomplete, model, int((time.monotonic() - started) * 1000))
                                    exc.usage.update(summaries.counts)
                                    raise exc
                                raise ProviderInterrupted("provider_incomplete")
                            elif kind in ("error", "response.failed"):
                                failure = event.get("error") or (event.get("response") or {}).get("error") or {}
                                raise ProviderInterrupted(_failure_reason(failure.get("code")))
                            else:
                                await summaries.event(event)
                        elif line.startswith("data:"):
                            data_lines.append(line[5:].lstrip(" "))
    except (httpx.TimeoutException, TimeoutError) as exc:
        raise ProviderInterrupted("provider_timeout") from exc
    except (httpx.HTTPError, json.JSONDecodeError, UnicodeError) as exc:
        raise ProviderInterrupted("provider_stream_interrupted") from exc
    if not isinstance(completed, dict):
        raise ProviderInterrupted("provider_stream_interrupted")
    if completed.get("status") != "completed":
        raise ProviderInterrupted("provider_incomplete")
    await summaries.snapshot(completed)
    texts = []
    for item in completed.get("output", []):
        if item.get("type") != "message":
            continue
        for part in item.get("content", []):
            if part.get("type") == "refusal":
                raise ProviderInterrupted("provider_refusal")
            if part.get("type") == "output_text" and isinstance(part.get("text"), str):
                texts.append(part["text"])
    if not texts:
        raise ProviderInterrupted("provider_incomplete")
    return ProviderResult(
        text="".join(texts), latency_ms=int((time.monotonic() - started) * 1000),
        usage={**_usage(completed, model), **summaries.counts},
        version=completed.get("model") or model,
    )
