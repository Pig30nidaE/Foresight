"""OpenAI-compatible chat streams for hosted Arena providers.

Reasoning is published where publishes_reasoning() says so: Grok on Vertex AI sends
a summary; Qwen4 on BAZE, Upstage and Ollama send the raw text because they offer no summary. For the
other providers only final assistant content is returned. Some BAZE models wrap
private reasoning in a leading thought block; discard that block without publishing it.
"""
import asyncio
import json
import re
import time

import httpx

from .common import (REQUEST_TIMEOUT_SECONDS, OutputBudgetExceeded,
                     ProviderInterrupted, ProviderResult, check_status, error_code, mark_timing, normalize_usage,
                     parse_sse_event, timing_enabled)
from .session import client_session, observe_response

ENDPOINTS = {
    "groq": "https://api.groq.com/openai/v1/chat/completions",
    "nvidia": "https://integrate.api.nvidia.com/v1/chat/completions",
    "vercel": "https://ai-gateway.vercel.sh/v1/chat/completions",
    "cerebras": "https://api.cerebras.ai/v1/chat/completions",
    "lg": "https://api.exaone.ai/v1/chat/completions",
    "upstage": "https://api.upstage.ai/v1/chat/completions",
    "ollama": "https://ollama.com/v1/chat/completions",
}
_THINK_TAG = re.compile(r"</?think\s*>", re.IGNORECASE)
_LEADING_THINK = re.compile(r"\A\s*<think\s*>", re.IGNORECASE)
_THINK_PREFIX = re.compile(r"</?(?:t(?:h(?:i(?:n(?:k\s*)?)?)?)?)?$", re.IGNORECASE)
_EXAONE_EFFORT = {"low": "low", "medium": "high", "high": "max"}


def _baze_qwen4(provider, model):
    """BAZE forwards Alibaba's own thinking controls and reasoning text for this family."""
    return provider == "baze" and model.startswith("qwen4")


def _payload(provider, model, prompt, effort):
    # Effort steers reasoning; a completion limit can cut off the move itself.
    payload = {"model": model, "messages": [{"role": "user", "content": prompt}], "stream": True}
    if provider in ("groq", "nvidia", "lg", "baze", "vertex", "upstage", "ollama"):
        payload["stream_options"] = {"include_usage": True}
    if provider == "groq":
        payload.update(reasoning_effort=effort, include_reasoning=False)
    elif provider == "vercel":
        payload["reasoning"] = {"effort": effort, "exclude": True}
    elif provider == "cerebras":
        payload.update(reasoning_effort=effort, reasoning_format="parsed")
    elif provider == "lg":
        payload["reasoning_effort"] = _EXAONE_EFFORT[effort]
    elif provider == "upstage":
        payload["reasoning_effort"] = effort  # Solar does not reason at all when this is omitted
    elif _baze_qwen4(provider, model):
        payload["enable_thinking"] = True
        if effort == "medium":
            # Medium would silently run as high. Capping its thinking at what medium means for
            # Qwen 3.8 is the closest match; the two settings cannot be combined.
            payload["thinking_budget"] = 16_384
        else:
            payload["reasoning_effort"] = effort
    elif provider == "ollama":
        # These two have only low, high and max. Ollama silently replaces an unknown level
        # with the model's default, which is max for GLM.
        no_medium = model.startswith(("deepseek-v4", "glm-5.4"))
        payload["reasoning_effort"] = "high" if no_medium and effort == "medium" else effort
    elif provider == "vertex" and model.startswith("grok-"):
        payload.update(model=f"xai/{model}", reasoning_effort=effort)
    elif provider == "nvidia":
        # Nemotron Ultra has two thinking modes: efficient (medium) and full.
        payload["chat_template_kwargs"] = {"enable_thinking": True, "medium_effort": effort != "high"}
    return payload


async def _records(response):
    """Yield complete SSE records, including the terminal sentinel."""
    lines = []
    async for line in response.aiter_lines():
        if not line:
            if lines:
                record = "\n".join(lines)
                yield record
                lines.clear()
        elif line.startswith("data:"):
            lines.append(line[5:].lstrip(" "))
    if lines:
        raise ProviderInterrupted("provider_stream_interrupted")


def _usage(raw):
    details = raw.get("completion_tokens_details")
    if details is None:
        details = {}
    if not isinstance(details, dict):
        raise ProviderInterrupted("provider_stream_interrupted")
    result = {"input_tokens": raw.get("prompt_tokens"), "output_tokens": raw.get("completion_tokens"),
              "reasoning_tokens": details.get("reasoning_tokens", raw.get("reasoning_tokens"))}
    if any(value is not None and (type(value) is not int or value < 0) for value in result.values()):
        raise ProviderInterrupted("provider_stream_interrupted")
    # Grok leaves reasoning out of completion_tokens; everyone else counts it there.
    if (None not in result.values() and result["reasoning_tokens"]
            and raw.get("total_tokens") == sum(result.values())):
        result["output_tokens"] += result["reasoning_tokens"]
    details = raw.get("prompt_tokens_details") or {}
    if isinstance(details, dict):
        for source, target in (("cached_tokens", "cached_input_tokens"),
                               ("cache_write_tokens", "cache_write_input_tokens")):
            value = details.get(source)
            if type(value) is int and value >= 0:
                result[target] = value
    return result


async def _vercel_requires_verification(response: httpx.Response) -> bool:
    await response.aread()
    try:
        body = response.json()
    except ValueError:
        return False
    error = body.get("error") if isinstance(body, dict) else None
    return isinstance(error, dict) and error.get("type") == "customer_verification_required"


def _without_leading_thought(text):
    opening = _LEADING_THINK.match(text)
    closing = _THINK_TAG.search(text, opening.end()) if opening else None
    if closing is None or not closing[0].startswith("</"):
        raise ProviderInterrupted("provider_stream_interrupted")
    answer = text[closing.end():].strip()
    if _THINK_TAG.search(answer) or _THINK_PREFIX.search(answer):
        raise ProviderInterrupted("provider_stream_interrupted")
    return answer


def publishes_reasoning(provider: str, model: str) -> bool:
    return provider in ("upstage", "ollama") or _baze_qwen4(provider, model) or (provider == "vertex" and model.startswith("grok-"))


async def request_move(model, prompt, on_summary, *, provider, key, effort, endpoint=None,
                       total_timeout=REQUEST_TIMEOUT_SECONDS):
    payload = _payload(provider, model, prompt, effort)
    started = time.monotonic()
    text, raw_usage = [], {}
    first_content_at = None
    capturing_timing = timing_enabled()
    version, finish, done = model, None, False
    publishes_thought = publishes_reasoning(provider, model)
    try:
        async with asyncio.timeout(total_timeout):
            async with client_session() as client:
                async with client.stream("POST", endpoint or ENDPOINTS[provider],
                                         headers={"Authorization": f"Bearer {key}"}, json=payload) as response:
                    mark_timing("headers_ms")
                    observe_response(response)
                    if provider == "vercel" and response.status_code == 403 and await _vercel_requires_verification(response):
                        raise ProviderInterrupted("provider_verification_required")
                    check_status(response)
                    async for record in _records(response):
                        if done:
                            raise ProviderInterrupted("provider_stream_interrupted")
                        if record == "[DONE]":
                            done = True
                            continue
                        event = parse_sse_event(record)
                        if not isinstance(event, dict) or event.get("error"):
                            raise ProviderInterrupted("provider_stream_interrupted", detail=error_code(
                                event.get("error") if isinstance(event, dict) else None))
                        event_model = event.get("model")
                        if event_model is not None:
                            if not isinstance(event_model, str) or not event_model:
                                raise ProviderInterrupted("provider_stream_interrupted")
                            version = event_model
                        usage = event.get("usage")
                        if usage is None and provider == "groq" and event.get("x_groq") is not None:
                            if not isinstance(event["x_groq"], dict):
                                raise ProviderInterrupted("provider_stream_interrupted")
                            usage = event["x_groq"].get("usage")
                        if usage is not None:
                            if not isinstance(usage, dict):
                                raise ProviderInterrupted("provider_stream_interrupted")
                            raw_usage.update(usage)
                            _usage(raw_usage)
                        choices = event.get("choices")
                        if not isinstance(choices, list) or len(choices) > 1:
                            raise ProviderInterrupted("provider_stream_interrupted")
                        if not choices:
                            continue
                        choice = choices[0]
                        if not isinstance(choice, dict) or choice.get("index") != 0 or finish is not None:
                            raise ProviderInterrupted("provider_stream_interrupted")
                        delta = choice.get("delta")
                        # Compatible streams can send role:null after the opening assistant chunk.
                        if not isinstance(delta, dict) or delta.get("role") not in (None, "assistant"):
                            raise ProviderInterrupted("provider_stream_interrupted")
                        if delta.get("tool_calls") or delta.get("function_call"):
                            raise ProviderInterrupted("provider_stream_interrupted")
                        if provider == "baze" and delta.get("refusal"):
                            raise ProviderInterrupted("provider_refusal")
                        thought = delta.get("reasoning" if provider in ("upstage", "ollama") else "reasoning_content")
                        if publishes_thought and isinstance(thought, str) and thought:
                            await on_summary(thought)
                        content = delta.get("content")
                        if content is not None:
                            if not isinstance(content, str):
                                raise ProviderInterrupted("provider_stream_interrupted")
                            if capturing_timing and content and first_content_at is None:
                                first_content_at = time.monotonic()
                            text.append(content)
                        reason = choice.get("finish_reason")
                        if reason is not None:
                            if not isinstance(reason, str) or not reason:
                                raise ProviderInterrupted("provider_stream_interrupted")
                            finish = reason
    except (httpx.TimeoutException, TimeoutError):
        raise ProviderInterrupted("provider_timeout") from None
    except (httpx.HTTPError, json.JSONDecodeError, UnicodeError) as exc:
        raise ProviderInterrupted("provider_stream_interrupted", detail=type(exc).__name__) from None
    finally:
        answer = "".join(text)
        tagged = _THINK_TAG.search(answer) is not None
        partial_tag = (first_content_at is not None or provider == "baze") and _THINK_PREFIX.search(answer) is not None
        # The first tagged chunk was reasoning, not time-to-first final answer.
        if first_content_at is not None and not tagged and not partial_tag:
            mark_timing("first_content_ms", when=first_content_at)
    latency = int((time.monotonic() - started) * 1000)
    if not done or finish is None:
        raise ProviderInterrupted("provider_stream_interrupted", detail="ended_early")
    if provider == "baze" and finish in ("content_filter", "refusal"):
        raise ProviderInterrupted("provider_refusal")
    if tagged and provider != "baze":
        raise ProviderInterrupted("provider_stream_interrupted")
    normalized_usage = normalize_usage(_usage(raw_usage), provider, model)
    if finish == "length":
        raise OutputBudgetExceeded({"model": version}, model, latency, normalized_usage=normalized_usage)
    if tagged:
        answer = _without_leading_thought(answer)
    elif provider == "baze" and partial_tag:
        raise ProviderInterrupted("provider_stream_interrupted")
    if finish != "stop" or not answer:
        raise ProviderInterrupted("provider_incomplete")
    return ProviderResult(answer, latency, normalized_usage, version)
