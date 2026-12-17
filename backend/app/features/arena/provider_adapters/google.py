"""Gemini GenerateContent streaming with public thought summaries."""
import asyncio
import json
import time

import httpx

from .common import (REQUEST_TIMEOUT_SECONDS, OutputBudgetExceeded,
                     ProviderInterrupted, ProviderResult, check_status, events, mark_timing, normalize_usage)
from .session import client_session, observe_response


def _usage(raw):
    candidates, thoughts = raw.get("candidatesTokenCount"), raw.get("thoughtsTokenCount")
    output = candidates + thoughts if type(candidates) is int and type(thoughts) is int else candidates
    result = {"input_tokens": raw.get("promptTokenCount"), "output_tokens": output,
              "reasoning_tokens": thoughts}
    cached = raw.get("cachedContentTokenCount")
    if type(cached) is int and cached >= 0:
        result["cached_input_tokens"] = cached
    return normalize_usage(result, "google", "")


async def request_move(model, prompt, on_summary, *, key, effort, endpoint=None, total_timeout=REQUEST_TIMEOUT_SECONDS):
    url = endpoint or f"https://generativelanguage.googleapis.com/v1beta/models/{model}:streamGenerateContent?alt=sse"
    payload = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
               "generationConfig": {"thinkingConfig": {"thinkingLevel": effort.upper(), "includeThoughts": True}}}
    started = time.monotonic()
    raw_usage, text = {}, []
    version, finish = model, None
    try:
        async with asyncio.timeout(total_timeout):
            async with client_session() as client:
                async with client.stream("POST", url, headers={"x-goog-api-key": key}, json=payload) as response:
                    mark_timing("headers_ms")
                    observe_response(response)
                    check_status(response)
                    async for event in events(response):
                        if event.get("error"):
                            raise ProviderInterrupted("provider_stream_interrupted")
                        if (event.get("promptFeedback") or {}).get("blockReason"):
                            raise ProviderInterrupted("provider_refusal")
                        version = event.get("modelVersion") or version
                        raw_usage.update(event.get("usageMetadata") or {})
                        for candidate in event.get("candidates") or []:
                            if candidate.get("index", 0) != 0:
                                continue
                            finish = candidate.get("finishReason") or finish
                            for part in (candidate.get("content") or {}).get("parts") or []:
                                value = part.get("text")
                                if isinstance(value, str):
                                    if part.get("thought") is True:
                                        if value:
                                            await on_summary(value)
                                    else:
                                        if value:
                                            mark_timing("first_content_ms")
                                        text.append(value)
    except (httpx.TimeoutException, TimeoutError) as exc:
        raise ProviderInterrupted("provider_timeout") from exc
    except (httpx.HTTPError, json.JSONDecodeError, UnicodeError, TypeError, AttributeError) as exc:
        raise ProviderInterrupted("provider_stream_interrupted", detail=type(exc).__name__) from exc
    latency = int((time.monotonic() - started) * 1000)
    if finish == "MAX_TOKENS":
        raise OutputBudgetExceeded({"model": version}, model, latency, normalized_usage=_usage(raw_usage))
    if finish in ("SAFETY", "RECITATION", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII"):
        raise ProviderInterrupted("provider_refusal")
    if finish != "STOP" or not any(text):
        raise ProviderInterrupted("provider_incomplete" if finish else "provider_stream_interrupted")
    return ProviderResult("".join(text), latency, _usage(raw_usage), version)
