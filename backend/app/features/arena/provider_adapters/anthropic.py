"""Anthropic Messages: adaptive thinking with its readable summaries forwarded."""
import asyncio
import json
import time

import httpx

from ..provider_policy import anthropic_headers
from .common import (REQUEST_TIMEOUT_SECONDS, OutputBudgetExceeded,
                     ProviderInterrupted, ProviderResult, check_status, events, mark_timing)
from .session import client_session, observe_response


_MESSAGES_ENDPOINT = "https://api.anthropic.com/v1/messages"
_CHESS_OUTPUT = {
    "type": "json_schema",
    "schema": {
        "type": "object",
        "properties": {
            "move": {"type": "string"},
            "lines": {"type": "array", "items": {"type": "array", "items": {"type": "string"}}},
            "comment": {"type": "string"},
        },
        "required": ["move"],
        "additionalProperties": False,
    },
}


def _stop_details(raw):
    if not isinstance(raw, dict) or raw.get("type") != "refusal":
        return None
    category, explanation = raw.get("category"), raw.get("explanation")
    return {
        "type": "refusal",
        "category": category[:100] if isinstance(category, str) else None,
        "explanation": explanation[:1000] if isinstance(explanation, str) else None,
    }


def _usage(raw):
    inputs = raw.get("input_tokens")
    if type(inputs) is int:
        for field in ("cache_creation_input_tokens", "cache_read_input_tokens"):
            value = raw.get(field)
            if type(value) is int:
                inputs += value
    result = {"input_tokens": inputs, "output_tokens": raw.get("output_tokens"), "reasoning_tokens": None}
    for source, target in (("cache_read_input_tokens", "cached_input_tokens"),
                           ("cache_creation_input_tokens", "cache_write_input_tokens")):
        value = raw.get(source)
        if type(value) is int and value >= 0:
            result[target] = value
    return result


def _complete(text):
    try:
        return isinstance(json.loads(text), dict)
    except ValueError:
        return False


async def request_move(model, prompt, on_summary, *, key, effort, endpoint=_MESSAGES_ENDPOINT,
                       total_timeout=REQUEST_TIMEOUT_SECONDS):
    # Messages requires max_tokens. Use the model maximum for the registered
    # adaptive Claude models, never a per-move allocation or thinking budget.
    payload = {"model": model, "messages": [{"role": "user", "content": prompt}],
               "max_tokens": 128_000, "stream": True,
               "thinking": {"type": "adaptive", "display": "summarized"},
               "output_config": {"effort": effort, "format": _CHESS_OUTPUT}}
    started = time.monotonic()
    raw_usage, blocks, text = {}, {}, []
    version, stop_reason, started_message, stopped = model, None, False, False
    stop_details = None
    try:
        async with asyncio.timeout(total_timeout):
            async with client_session() as client:
                headers = anthropic_headers(key, direct=endpoint == _MESSAGES_ENDPOINT)
                async with client.stream("POST", endpoint, headers=headers, json=payload) as response:
                    mark_timing("headers_ms")
                    observe_response(response)
                    check_status(response)
                    async for event in events(response):
                        kind = event.get("type")
                        if kind == "message_start":
                            started_message = True
                            message = event.get("message") or {}
                            version = message.get("model") or model
                            raw_usage.update(message.get("usage") or {})
                        elif kind == "content_block_start":
                            block = event.get("content_block") or {}
                            index, block_type = event.get("index"), block.get("type")
                            # A finished answer cannot be revised. Thinking again after it can
                            # loop for minutes, so judge the answer already given.
                            if block_type == "thinking" and _complete("".join(text)):
                                raw_usage["output_tokens"] = None  # the final count never arrives
                                stop_reason, stopped = "end_turn", True
                                break
                            blocks[index] = block_type
                            if block_type == "thinking" and isinstance(block.get("thinking"), str) and block["thinking"]:
                                await on_summary(block["thinking"])
                            if block_type == "text" and isinstance(block.get("text"), str):
                                if block["text"]:
                                    mark_timing("first_content_ms")
                                text.append(block["text"])
                        elif kind == "content_block_delta":
                            delta = event.get("delta") or {}
                            block_type = blocks.get(event.get("index"))
                            if (block_type == "thinking" and delta.get("type") == "thinking_delta"
                                    and isinstance(delta.get("thinking"), str) and delta["thinking"]):
                                await on_summary(delta["thinking"])
                            if block_type == "text" and delta.get("type") == "text_delta" and isinstance(delta.get("text"), str):
                                if delta["text"]:
                                    mark_timing("first_content_ms")
                                text.append(delta["text"])
                        elif kind == "content_block_stop":
                            blocks.pop(event.get("index"), None)
                        elif kind == "message_delta":
                            delta = event.get("delta") or {}
                            stop_reason = delta.get("stop_reason") or stop_reason
                            if "stop_details" in delta:
                                stop_details = _stop_details(delta["stop_details"])
                            raw_usage.update(event.get("usage") or {})
                        elif kind == "message_stop":
                            stopped = True
                            break
                        elif kind == "error":
                            raise ProviderInterrupted("provider_stream_interrupted")
    except (httpx.TimeoutException, TimeoutError) as exc:
        raise ProviderInterrupted("provider_timeout") from exc
    except (httpx.HTTPError, json.JSONDecodeError, UnicodeError, TypeError, AttributeError) as exc:
        raise ProviderInterrupted("provider_stream_interrupted", detail=type(exc).__name__) from exc
    latency = int((time.monotonic() - started) * 1000)
    if not started_message or not stopped:
        raise ProviderInterrupted("provider_stream_interrupted")
    if stop_reason == "max_tokens":
        raise OutputBudgetExceeded({"model": version}, model, latency, normalized_usage=_usage(raw_usage))
    if stop_reason == "refusal":
        raise ProviderInterrupted("provider_refusal", stop_details=stop_details)
    if stop_reason not in ("end_turn", "stop_sequence") or not any(text):
        raise ProviderInterrupted("provider_incomplete")
    return ProviderResult("".join(text), latency, _usage(raw_usage), version)
