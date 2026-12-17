"""Stateless provider calls for arena games.

Only documented public reasoning summaries are forwarded; private reasoning items
and their metadata are deliberately ignored.
"""

import asyncio
import json
import time
from typing import Awaitable, Callable

import httpx

from .common import (REQUEST_TIMEOUT_SECONDS, ProviderInterrupted,
                     OutputBudgetExceeded, ProviderResult, error_code, mark_timing, parse_sse_event, usage as _usage)
from .session import client_session, observe_response
from ..provider_policy import META_RESPONSES


# Gateways reuse this format at their own prices, so only these have known ones.
_PRICED_AS = {"https://api.openai.com/v1/responses": "openai", META_RESPONSES: "meta"}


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


def _mark_response_content(response):
    if not isinstance(response, dict):
        return
    for item in response.get("output") or []:
        if isinstance(item, dict) and item.get("type") == "message":
            for part in item.get("content") or []:
                if (isinstance(part, dict) and part.get("type") == "output_text"
                        and isinstance(part.get("text"), str) and part["text"]):
                    mark_timing("first_content_ms")
                    return


async def request_move(
    model: str, prompt: str, on_summary: Callable[[str], Awaitable[None]],
    *, total_timeout: float | None = REQUEST_TIMEOUT_SECONDS,
    key: str, effort: str, endpoint: str = "https://api.openai.com/v1/responses",
) -> ProviderResult:
    """Make one independent Responses API request, with no tools or state."""
    # With "auto" or "detailed" most moves came back without any summary.
    payload = {
        "model": model,
        "input": prompt,
        "reasoning": {"effort": effort, "summary": "concise"},
        "service_tier": "default",
        "store": False,
        "stream": True,
    }
    started = time.monotonic()
    completed = None
    summaries = _PublicSummaries(on_summary)
    try:
        async with asyncio.timeout(total_timeout):
            async with client_session() as client:
                async with client.stream(
                    "POST", endpoint,
                    headers={"Authorization": f"Bearer {key}"}, json=payload,
                ) as response:
                    mark_timing("headers_ms")
                    observe_response(response)
                    if response.status_code >= 300:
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
                        raise ProviderInterrupted(reason, detail=f"http_{response.status_code}")
                    data_lines = []
                    async for line in response.aiter_lines():
                        if line == "":
                            if not data_lines:
                                continue
                            raw = "\n".join(data_lines)
                            data_lines.clear()
                            if raw == "[DONE]":
                                continue
                            event = parse_sse_event(raw)
                            kind = event.get("type")
                            if kind == "response.output_text.delta" and isinstance(event.get("delta"), str) and event["delta"]:
                                mark_timing("first_content_ms")
                            elif kind == "response.output_text.done" and isinstance(event.get("text"), str) and event["text"]:
                                mark_timing("first_content_ms")
                            if kind == "response.completed":
                                completed = event.get("response")
                                _mark_response_content(completed)
                                break
                            elif kind == "response.incomplete":
                                incomplete = event.get("response") or {}
                                _mark_response_content(incomplete)
                                details = incomplete.get("incomplete_details") or {}
                                if details.get("reason") == "max_output_tokens":
                                    await summaries.snapshot(incomplete)
                                    exc = OutputBudgetExceeded(incomplete, model, int((time.monotonic() - started) * 1000),
                                                               normalized_usage=_usage(incomplete, model, _PRICED_AS.get(endpoint)))
                                    exc.usage.update(summaries.counts)
                                    raise exc
                                raise ProviderInterrupted("provider_incomplete")
                            elif kind in ("error", "response.failed"):
                                failure = event.get("error") or (event.get("response") or {}).get("error") or {}
                                raise ProviderInterrupted(_failure_reason(failure.get("code")), detail=error_code(failure))
                            else:
                                await summaries.event(event)
                        elif line.startswith("data:"):
                            data_lines.append(line[5:].lstrip(" "))
    except (httpx.TimeoutException, TimeoutError) as exc:
        raise ProviderInterrupted("provider_timeout") from exc
    except (httpx.HTTPError, json.JSONDecodeError, UnicodeError, TypeError, AttributeError) as exc:
        raise ProviderInterrupted("provider_stream_interrupted", detail=type(exc).__name__) from exc
    if not isinstance(completed, dict):
        raise ProviderInterrupted("provider_stream_interrupted", detail="ended_early")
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
        usage={**_usage(completed, model, _PRICED_AS.get(endpoint)), **summaries.counts},
        version=completed.get("model") or model,
    )
