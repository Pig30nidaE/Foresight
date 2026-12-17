import asyncio
import json

import httpx
import pytest

from app.features.arena import provider_policy, providers
from app.features.arena.provider_adapters import anthropic, common, google

ORIGINAL_HTTPX_CLIENT = httpx.AsyncClient


def sse(*events):
    return "".join("data: " + json.dumps(event) + "\n\n" for event in events)


def setup(monkeypatch, provider, handler):
    native = {"anthropic": "claude-native", "google": "gemini-native"}[provider]
    key = {"anthropic": "ANTHROPIC_API_KEY", "google": "GEMINI_API_KEY"}[provider]
    monkeypatch.setenv(key, "secret-key")
    module = {"anthropic": anthropic, "google": google}[provider]
    monkeypatch.setattr(module.httpx, "AsyncClient", lambda **kwargs: ORIGINAL_HTTPX_CLIENT(transport=httpx.MockTransport(handler), **kwargs))
    return {"id": "alias", "provider": provider, "api_model_id": native, "reasoning_effort": "high"}


def invoke(config, summaries):
    async def collect(value):
        summaries.append(value)
    return asyncio.run(providers.request_move("alias", "prompt", collect, configuration=config))


@pytest.mark.parametrize("workspace_id", [None, "wrkspc_01AbCdEfGhJkLmNpQrStUvWx"])
def test_anthropic_summary_move_and_usage(monkeypatch, workspace_id):
    if workspace_id is None:
        monkeypatch.delenv("ANTHROPIC_WORKSPACE_ID", raising=False)
    else:
        monkeypatch.setenv("ANTHROPIC_WORKSPACE_ID", workspace_id)
    def handler(request):
        assert request.url.host == "api.anthropic.com"
        assert request.headers["x-api-key"] == "secret-key"
        assert request.headers["anthropic-version"] == "2026-10-21"
        assert request.headers.get("anthropic-workspace-id") == workspace_id
        payload = json.loads(request.content)
        assert payload["model"] == "claude-native" and payload["max_tokens"] == 128_000
        assert payload["thinking"] == {"type": "adaptive", "display": "summarized"}
        assert payload["output_config"]["effort"] == "high" and "tools" not in payload
        output = payload["output_config"]["format"]
        assert output["type"] == "json_schema" and output["schema"]["required"] == ["move"]
        assert set(output["schema"]["properties"]) == {"move", "lines", "comment"}
        return httpx.Response(200, text=sse(
            {"type": "message_start", "message": {"model": "claude-version", "usage": {"input_tokens": 10, "cache_read_input_tokens": 5, "cache_creation_input_tokens": 3}}},
            {"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": "public"}},
            {"type": "content_block_delta", "index": 0, "delta": {"type": "thinking_delta", "thinking": " summary"}},
            {"type": "content_block_delta", "index": 0, "delta": {"type": "signature_delta", "signature": "private"}},
            {"type": "content_block_start", "index": 1, "content_block": {"type": "redacted_thinking", "data": "private"}},
            {"type": "content_block_start", "index": 2, "content_block": {"type": "text", "text": ""}},
            {"type": "content_block_delta", "index": 2, "delta": {"type": "text_delta", "text": "e2e4"}},
            {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 7}},
            {"type": "message_stop"}))
    config = setup(monkeypatch, "anthropic", handler)
    summaries = []
    result = invoke(config, summaries)
    assert providers.requests_public_summary(config)
    assert summaries == ["public", " summary"] and result.text == "e2e4"
    assert result.version == "claude-version"
    assert result.usage == {"input_tokens": 18, "output_tokens": 7, "reasoning_tokens": None,
                            "cached_input_tokens": 5, "cache_write_input_tokens": 3}


@pytest.mark.parametrize("details,expected", [
    ({"type": "refusal", "category": "cyber", "explanation": "Declined.", "private": "secret"},
     {"type": "refusal", "category": "cyber", "explanation": "Declined."}),
    ({"type": "refusal", "category": None, "explanation": None},
     {"type": "refusal", "category": None, "explanation": None}),
    ({"type": "refusal", "category": ["secret"], "explanation": 42},
     {"type": "refusal", "category": None, "explanation": None}),
    ({"type": "refusal", "category": "c" * 101, "explanation": "e" * 1001},
     {"type": "refusal", "category": "c" * 100, "explanation": "e" * 1000}),
    ({"type": "other", "category": "secret"}, None),
    (None, None),
    ("invalid", None),
])
def test_anthropic_refusal_details_are_bounded_and_partial_move_discarded(monkeypatch, details, expected):
    config = setup(monkeypatch, "anthropic", lambda request: httpx.Response(200, text=sse(
        {"type": "message_start", "message": {}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": "e2e4"}},
        {"type": "message_delta", "delta": {"stop_reason": "refusal", "stop_details": details}},
        {"type": "message_stop"})))
    with pytest.raises(providers.ProviderInterrupted, match="^provider_refusal$") as exc:
        invoke(config, [])
    assert exc.value.stop_details == expected


@pytest.mark.parametrize("provider", ["anthropic", "baze"])
def test_claude_annotation_and_nonmate_resignation_with_private_thinking(monkeypatch, provider):
    from app.features.arena.play import play

    events = []
    answers = iter([{"move": "e4", "lines": [["e4", "e5"]], "comment": "Central control"}, {"move": "GG"}])

    def handle(request):
        payload = json.loads(request.content)
        assert payload["thinking"] == {"type": "adaptive", "display": "summarized"}
        assert payload["output_config"]["format"]["type"] == "json_schema"
        prompt = payload["messages"][0]["content"]
        assert '"lines"' in prompt and '"comment"' in prompt and "Resignation is allowed." in prompt
        return httpx.Response(200, text=sse(
            {"type": "message_start", "message": {"usage": {"input_tokens": 113}}},
            {"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": ""}},
            {"type": "content_block_delta", "index": 0, "delta": {"type": "signature_delta", "signature": "secret"}},
            {"type": "content_block_start", "index": 1, "content_block": {"type": "text", "text": ""}},
            {"type": "content_block_delta", "index": 1, "delta": {"type": "text_delta", "text": json.dumps(next(answers))}},
            {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 45}},
            {"type": "message_stop"}))

    config = setup(monkeypatch, "anthropic", handle)
    config.update(provider=provider, api_model_id="claude-sonnet-5-5")
    monkeypatch.setenv("BAZE_API_KEY", "gateway-key")

    async def emit(kind, ply, data):
        events.append((kind, data))

    result = asyncio.run(play("alias", "alias", None, [], 2, emit, lambda *_: None,
                              model_settings={"white": config, "black": config}, prompt_variant="san"))
    assert result == {"status": "completed", "reason": "resignation", "resigned_color": "black", "result": "1-0"}
    assert [e["uci"] for kind, e in events if kind == "move"] == ["e2e4"]
    assert not any(kind == "summary" for kind, _ in events) and "secret" not in str(events)
    attempts = [e for kind, e in events if kind == "attempt"]
    assert attempts[0]["analysis"] == {"lines": [["e2e4", "e7e5"]], "comment": "Central control"}
    assert all(e["summary_requested"] and e["usage"]["output_tokens"] == 45 for e in attempts)


def test_anthropic_refusal_without_details(monkeypatch):
    config = setup(monkeypatch, "anthropic", lambda request: httpx.Response(200, text=sse(
        {"type": "message_start", "message": {}},
        {"type": "message_delta", "delta": {"stop_reason": "refusal"}},
        {"type": "message_stop"})))
    with pytest.raises(providers.ProviderInterrupted, match="^provider_refusal$") as exc:
        invoke(config, [])
    assert exc.value.stop_details is None


def test_google_payload_summary_privacy_and_usage(monkeypatch):
    def handler(request):
        assert str(request.url) == "https://generativelanguage.googleapis.com/v1beta/models/gemini-native:streamGenerateContent?alt=sse"
        assert request.headers["x-goog-api-key"] == "secret-key"
        payload = json.loads(request.content)
        assert payload["generationConfig"] == {"thinkingConfig": {"thinkingLevel": "HIGH", "includeThoughts": True}}
        assert "tools" not in payload
        return httpx.Response(200, text=sse(
            {"modelVersion": "gemini-version", "candidates": [{"content": {"parts": [{"thought": True, "text": "public", "thoughtSignature": "private"}, {"text": "e2e4", "thoughtSignature": "private"}]}}]},
            {"candidates": [{"finishReason": "STOP"}], "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 3, "thoughtsTokenCount": 5}}))
    config = setup(monkeypatch, "google", handler)
    summaries = []
    result = invoke(config, summaries)
    assert summaries == ["public"] and result.text == "e2e4" and result.version == "gemini-version"
    assert result.usage == {"input_tokens": 10, "output_tokens": 8, "reasoning_tokens": 5}


@pytest.mark.parametrize("location,host", [
    ("", "aiplatform.googleapis.com"),
    ("europe-west4", "europe-west4-aiplatform.googleapis.com"),
    ("us", "aiplatform.us.rep.googleapis.com"),
    ("eu", "aiplatform.eu.rep.googleapis.com"),
])
def test_vertex_stream_is_scoped_to_the_billing_project(monkeypatch, location, host):
    def handler(request):
        assert str(request.url) == (
            f"https://{host}/v1/projects/arena-billing/locations/{location or 'global'}"
            "/publishers/google/models/gemini-3.8-flash:streamGenerateContent?alt=sse"
        )
        assert request.headers["x-goog-api-key"] == "vertex-key"
        assert json.loads(request.content)["generationConfig"]["thinkingConfig"] == {
            "thinkingLevel": "HIGH", "includeThoughts": True,
        }
        return httpx.Response(200, text=sse(
            {"candidates": [{"content": {"parts": [
                {"thought": True, "text": "public summary", "thoughtSignature": "private"},
                {"text": "e2e4"},
            ]}}]},
            {"candidates": [{"finishReason": "STOP"}], "usageMetadata": {
                "promptTokenCount": 10, "candidatesTokenCount": 3, "thoughtsTokenCount": 5,
            }},
        ))

    config = setup(monkeypatch, "google", handler)
    config.update(provider="vertex", api_model_id="gemini-3.8-flash")
    monkeypatch.setenv("VERTEX_AI_API_KEY", "vertex-key")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "arena-billing")
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", location)

    assert providers.requests_public_summary(config)
    summaries = []
    result = invoke(config, summaries)
    assert summaries == ["public summary"] and result.text == "e2e4"
    assert result.usage == {"input_tokens": 10, "output_tokens": 8, "reasoning_tokens": 5}


@pytest.mark.parametrize("env,value", [
    ("VERTEX_AI_API_KEY", ""),
    ("GOOGLE_CLOUD_PROJECT", ""),
    ("GOOGLE_CLOUD_PROJECT", "arena-billing/locations/other"),
    ("GOOGLE_CLOUD_LOCATION", "example.com/path"),
])
def test_vertex_unconfigured_never_falls_back_to_developer_api(monkeypatch, env, value):
    config = setup(monkeypatch, "google", lambda request: pytest.fail("network must not be called"))
    config.update(provider="vertex", api_model_id="gemini-3.8-flash")
    monkeypatch.setenv("VERTEX_AI_API_KEY", "vertex-key")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "arena-billing")
    monkeypatch.setenv("GOOGLE_CLOUD_LOCATION", "global")
    monkeypatch.setenv(env, value)

    with pytest.raises(providers.ProviderInterrupted, match="^provider_unavailable$"):
        invoke(config, [])


@pytest.mark.parametrize("provider,event,reason", [
    ("anthropic", {"type": "message_delta", "delta": {"stop_reason": "max_tokens"}, "usage": {"output_tokens": 42}}, "provider_output_limit"),
    ("anthropic", {"type": "message_delta", "delta": {"stop_reason": "refusal"}}, "provider_refusal"),
    ("anthropic", {"type": "error", "error": {"message": "secret"}}, "provider_stream_interrupted"),
    ("google", {"candidates": [{"finishReason": "MAX_TOKENS"}], "usageMetadata": {"candidatesTokenCount": 42}}, "provider_output_limit"),
    ("google", {"promptFeedback": {"blockReason": "SAFETY"}}, "provider_refusal"),
    ("google", {"candidates": [{"finishReason": "SAFETY"}]}, "provider_refusal"),
    ("google", {"error": {"message": "secret"}}, "provider_stream_interrupted"),
])
def test_termination_and_errors_are_sanitized(monkeypatch, provider, event, reason):
    prefix = [{"type": "message_start", "message": {}}] if provider == "anthropic" else []
    terminal = [{"type": "message_stop"}] if provider == "anthropic" else []
    config = setup(monkeypatch, provider, lambda request: httpx.Response(200, text=sse(*prefix, event, *terminal)))
    with pytest.raises(providers.ProviderInterrupted, match=f"^{reason}$") as exc:
        invoke(config, [])
    if reason == "provider_output_limit":
        assert isinstance(exc.value, providers.OutputBudgetExceeded)
        assert exc.value.usage["output_tokens"] == 42
    elif reason == "provider_refusal":
        assert exc.value.stop_details is None


@pytest.mark.parametrize("provider", ["anthropic", "google"])
def test_missing_finish_http_and_network_fail_closed(monkeypatch, provider):
    config = setup(monkeypatch, provider, lambda request: httpx.Response(200, text=sse({})))
    with pytest.raises(providers.ProviderInterrupted, match="^provider_stream_interrupted$"):
        invoke(config, [])
    config = setup(monkeypatch, provider, lambda request: httpx.Response(401, text="private"))
    with pytest.raises(providers.ProviderInterrupted, match="^provider_auth$"):
        invoke(config, [])
    def fail(request):
        raise httpx.ConnectError("private", request=request)
    config = setup(monkeypatch, provider, fail)
    with pytest.raises(providers.ProviderInterrupted, match="^provider_stream_interrupted$"):
        invoke(config, [])


def test_policy_blocks_missing_key_and_identity_mismatch(monkeypatch):
    config = setup(monkeypatch, "google", lambda request: pytest.fail("network must not be called"))
    monkeypatch.delenv("GEMINI_API_KEY")
    with pytest.raises(providers.ProviderInterrupted, match="^provider_unavailable$"):
        invoke(config, [])
    config["id"] = "other"
    with pytest.raises(providers.ProviderInterrupted, match="^provider_unavailable$"):
        invoke(config, [])


@pytest.mark.parametrize("provider,model,path,key_env,header,auth,cap_field,effort_field,events", [
    ("openai", "gpt-6.2-sol", "/v1/gateway/responses/", "OPENAI_API_KEY", "authorization", "Bearer baze-test",
     "max_output_tokens", "reasoning", (
         {"type": "response.completed", "response": {"status": "completed",
          "usage": {"input_tokens": 10, "output_tokens": 7, "input_tokens_details": {"cached_tokens": 2}},
          "output": [{"type": "message", "content": [{"type": "output_text", "text": "e2e4"}]}]}},
     )),
    ("anthropic", "claude-sonnet-5-5", "/v1/gateway/claude/v1/messages/", "ANTHROPIC_API_KEY", "x-api-key", "baze-test",
     "max_tokens", "output_config", (
         {"type": "message_start", "message": {"usage": {"input_tokens": 10}}},
         {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": "e2e4"}},
         {"type": "message_delta", "delta": {"stop_reason": "end_turn"}, "usage": {"output_tokens": 7}},
         {"type": "message_stop"},
     )),
])
def test_baze_routes_models_without_native_fallback(
    monkeypatch, provider, model, path, key_env, header, auth, cap_field, effort_field, events
):
    def handle(request):
        assert str(request.url) == "https://factchat-cloud.mindlogic.ai" + path
        assert request.headers[header] == auth
        assert "anthropic-workspace-id" not in request.headers
        payload = json.loads(request.content)
        assert payload["model"] == model
        if provider == "anthropic":
            assert payload[cap_field] == 128_000
        else:
            assert cap_field not in payload
        assert payload[effort_field]["effort"] == "medium"
        return httpx.Response(200, text=sse(*events))

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: ORIGINAL_HTTPX_CLIENT(
        transport=httpx.MockTransport(handle), **kwargs))
    monkeypatch.setenv(key_env, "native-test")
    monkeypatch.setenv("ANTHROPIC_WORKSPACE_ID", "wrkspc_01AbCdEfGhJkLmNpQrStUvWx")
    monkeypatch.delenv("BAZE_API_KEY", raising=False)
    config = {"id": "alias", "provider": "baze", "api_model_id": model, "reasoning_effort": "medium"}
    with pytest.raises(providers.ProviderInterrupted, match="^provider_unavailable$"):
        invoke(config, [])

    monkeypatch.setenv("BAZE_API_KEY", "baze-test")
    result = invoke(config, [])
    assert result.text == "e2e4" and result.usage["output_tokens"] == 7
    assert "estimated_cost_usd" not in result.usage


@pytest.mark.parametrize("model,effort,summary", [
    ("gemini-3.8-flash", "medium", True), ("gemini-4-carbon", "high", False),
])
def test_baze_gemini_native_stream_separates_summary_answer_and_usage(monkeypatch, model, effort, summary):
    def handle(request):
        assert str(request.url) == f"https://factchat-cloud.mindlogic.ai/v1/gateway/gemini/v1beta/models/{model}:streamGenerateContent?alt=sse"
        assert request.headers["x-goog-api-key"] == "baze-test"
        payload = json.loads(request.content)
        assert payload["generationConfig"] == {"thinkingConfig": {"includeThoughts": True, "thinkingLevel": effort.upper()}}
        assert payload["contents"][0]["parts"] == [{"text": "prompt"}]
        parts = [{"thoughtSignature": "private"}]
        if summary:
            parts.extend([{"thought": True, "text": "If "}, {"thought": True, "text": "e4 e5"}])
        return httpx.Response(200, text=sse(
            {"candidates": [{"content": {"parts": parts}}]},
            {"candidates": [{"content": {"parts": [{"text": "e2e4", "thoughtSignature": "private"}]},
                             "finishReason": "STOP"}],
             "usageMetadata": {"promptTokenCount": 22, "candidatesTokenCount": 3, "thoughtsTokenCount": 100}},
        ))

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: ORIGINAL_HTTPX_CLIENT(transport=httpx.MockTransport(handle), **kw))
    monkeypatch.setenv("GEMINI_API_KEY", "not-the-gateway-key")
    monkeypatch.delenv("BAZE_API_KEY", raising=False)
    config = {"id": "alias", "provider": "baze", "api_model_id": model, "reasoning_effort": effort}
    with pytest.raises(providers.ProviderInterrupted, match="provider_unavailable"):
        invoke(config, [])
    monkeypatch.setenv("BAZE_API_KEY", "baze-test")
    assert providers.requests_public_summary(config)
    summaries = []
    result = invoke(config, summaries)
    assert summaries == (["If ", "e4 e5"] if summary else [])
    assert result.text == "e2e4"
    assert result.usage == {"input_tokens": 22, "output_tokens": 103, "reasoning_tokens": 100}


@pytest.mark.parametrize("workspace_id", ["", "wrkspc_01AbCdEfGhJkLmNpQrStUvWx"])
def test_anthropic_model_discovery_uses_the_configured_workspace(monkeypatch, workspace_id):
    from app.features.arena.provider_catalog import discover_models

    def handle(request):
        assert request.method == "GET" and request.url.host == "api.anthropic.com"
        assert request.url.path == "/v1/models" and request.headers["x-api-key"] == "claude-test"
        assert request.headers.get("anthropic-workspace-id") == (workspace_id or None)
        return httpx.Response(200, json={"data": [{"id": "claude-sonnet-5-5"}]})

    monkeypatch.setenv("ANTHROPIC_API_KEY", "claude-test")
    monkeypatch.setenv("ANTHROPIC_WORKSPACE_ID", f" {workspace_id} ")
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: ORIGINAL_HTTPX_CLIENT(
        transport=httpx.MockTransport(handle), **kwargs))
    assert asyncio.run(discover_models("anthropic")) == [{"api_model_id": "claude-sonnet-5-5"}]


def test_baze_discovery_accepts_chat_and_filters_incompatible_endpoints(monkeypatch):
    from app.features.arena.provider_catalog import discover_models

    def handle(request):
        assert str(request.url) == "https://factchat-cloud.mindlogic.ai/v1/gateway/models/?type=llm"
        assert request.headers["authorization"] == "Bearer baze-test"
        return httpx.Response(200, json={"data": [
            {"id": "gpt-6.2-sol", "type": "llm", "endpoints": ["/v1/gateway/responses/"]},
            {"id": "claude-sonnet-5-5", "type": "llm"},
            {"id": "claude-haiku-4-5-20251001", "type": "llm", "endpoints": ["/v1/gateway/chat/completions/"]},
            {"id": "gemini-4-carbon", "type": "llm", "endpoints": [
                "/v1/gateway/chat/completions/", "/v1/gateway/gemini/v1beta/models/gemini-4-carbon:generateContent"]},
            {"id": "deepseek-v4.1-flash", "type": "llm", "endpoints": ["/v1/gateway/chat/completions/"]},
            {"id": "deepseek-incompatible", "type": "llm", "endpoints": ["/v1/gateway/responses/"]},
            {"id": "google/gemma-4-31B-it", "type": "llm", "endpoints": ["/v1/gateway/chat/completions/"]},
            {"id": "gpt-audio", "type": "audio"},
            {"id": "gpt-audio-1.5", "type": "llm", "endpoints": ["/v1/gateway/chat/completions/"]},
        ]})

    monkeypatch.setenv("BAZE_API_KEY", "baze-test")
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: ORIGINAL_HTTPX_CLIENT(
        transport=httpx.MockTransport(handle), **kwargs))
    assert asyncio.run(discover_models("baze")) == [{"api_model_id": model} for model in (
        "claude-haiku-4-5-20251001", "claude-sonnet-5-5", "deepseek-v4.1-flash", "gemini-4-carbon",
        "google/gemma-4-31B-it", "gpt-6.2-sol", "gpt-audio-1.5",
    )]


def test_discovery_sanitizes_redirect_and_requires_credentials(monkeypatch):
    from app.features.arena.provider_catalog import ProviderCatalogError, discover_models

    monkeypatch.delenv("BAZE_API_KEY", raising=False)
    with pytest.raises(ProviderCatalogError) as exc:
        asyncio.run(discover_models("baze"))
    assert exc.value.status == 409
    monkeypatch.setenv("BAZE_API_KEY", "secret")
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: ORIGINAL_HTTPX_CLIENT(
        transport=httpx.MockTransport(lambda request: httpx.Response(
            302, headers={"location": "https://example.com/secret"})), **kwargs))
    with pytest.raises(ProviderCatalogError) as exc:
        asyncio.run(discover_models("baze"))
    assert exc.value.status == 502 and "secret" not in str(exc.value)


@pytest.mark.parametrize("provider,thought,answer,finish", [
    ("anthropic",
     {"type": "content_block_start", "index": 0, "content_block": {"type": "thinking", "thinking": "summary"}},
     {"type": "content_block_start", "index": 1, "content_block": {"type": "text", "text": "move"}},
     ({"type": "message_start", "message": {}}, {"type": "message_delta", "delta": {"stop_reason": "end_turn"}},
      {"type": "message_stop"})),
    ("google",
     {"candidates": [{"content": {"parts": [{"text": "summary", "thought": True}]}}]},
     {"candidates": [{"content": {"parts": [{"text": "move"}]}}]},
     ({"candidates": [{"finishReason": "STOP"}]},)),
])
def test_stream_timing_excludes_keepalive_and_summary(monkeypatch, provider, thought, answer, finish):
    from app.features.arena.provider_adapters.common import capture_timing

    with capture_timing() as timing:
        class Stream(httpx.AsyncByteStream):
            async def __aiter__(self):
                assert set(timing) == {"headers_ms"}
                yield b': heartbeat\n\ndata: {"type":"ping"}\n\n'
                assert "first_event_ms" not in timing
                yield sse(thought).encode()
                assert "first_event_ms" in timing and "first_content_ms" not in timing
                yield sse(answer).encode()
                assert "first_content_ms" in timing
                yield sse(*finish).encode()

        config = setup(monkeypatch, provider, lambda request: httpx.Response(200, stream=Stream()))
        assert invoke(config, []).text == "move"
    assert timing["headers_ms"] <= timing["first_event_ms"] <= timing["first_content_ms"]


def test_timing_contexts_are_isolated_across_concurrent_tasks():
    from app.features.arena.provider_adapters.common import capture_timing, mark_timing

    async def run():
        ready = asyncio.Event()
        async def first():
            with capture_timing() as timing:
                mark_timing("headers_ms")
                ready.set()
                await asyncio.sleep(0)
                assert set(timing) == {"headers_ms"}
                return timing
        async def second():
            with capture_timing() as timing:
                await ready.wait()
                mark_timing("first_event_ms")
                return timing
        return await asyncio.gather(first(), second())

    first, second = asyncio.run(run())
    assert set(first) == {"headers_ms"} and set(second) == {"first_event_ms"}


def test_openai_stream_timing_ignores_summary_and_records_delta(monkeypatch):
    from app.features.arena.provider_adapters.common import capture_timing

    with capture_timing() as timing:
        class Stream(httpx.AsyncByteStream):
            async def __aiter__(self):
                yield b': heartbeat\n\n'
                assert set(timing) == {"headers_ms"}
                yield sse({"type": "response.reasoning_summary_text.delta", "delta": "summary"}).encode()
                assert "first_event_ms" in timing and "first_content_ms" not in timing
                yield sse({"type": "response.output_text.delta", "delta": "move"}).encode()
                assert "first_content_ms" in timing
                yield sse({"type": "response.completed", "response": {"status": "completed",
                    "output": [{"type": "message", "content": [{"type": "output_text", "text": "move"}]}]}}).encode()

        monkeypatch.setenv("BAZE_API_KEY", "secret")
        monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: ORIGINAL_HTTPX_CLIENT(
            transport=httpx.MockTransport(lambda request: httpx.Response(200, stream=Stream())), **kwargs))
        config = {"id": "alias", "provider": "baze", "api_model_id": "gpt-6.2-sol", "reasoning_effort": "medium"}
        assert invoke(config, []).text == "move"
    assert timing["headers_ms"] <= timing["first_event_ms"] <= timing["first_content_ms"]


@pytest.mark.parametrize("provider", ["anthropic", "google"])
def test_http_failure_retains_only_headers_timing(monkeypatch, provider):
    from app.features.arena.provider_adapters.common import capture_timing

    config = setup(monkeypatch, provider, lambda request: httpx.Response(429))
    with capture_timing() as timing:
        with pytest.raises(providers.ProviderInterrupted, match="^provider_rate_limit$"):
            invoke(config, [])
    assert set(timing) == {"headers_ms"}


def test_openai_final_snapshot_timing_and_baze_limit_cost(monkeypatch):
    from app.features.arena.provider_adapters.common import capture_timing

    usage = {"input_tokens": 10, "output_tokens": 7, "input_tokens_details": {"cached_tokens": 2}}
    incomplete = {"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"},
                  "usage": usage, "output": [{"type": "message", "content": [
                      {"type": "output_text", "text": "move"}]}]}
    monkeypatch.setenv("BAZE_API_KEY", "secret")
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: ORIGINAL_HTTPX_CLIENT(
        transport=httpx.MockTransport(lambda request: httpx.Response(200, text=sse(
            {"type": "response.reasoning_summary_text.delta", "delta": "summary"},
            {"type": "response.incomplete", "response": incomplete}))), **kwargs))
    config = {"id": "alias", "provider": "baze", "api_model_id": "gpt-6.2-sol", "reasoning_effort": "medium"}
    with capture_timing() as timing:
        with pytest.raises(providers.OutputBudgetExceeded) as exc:
            invoke(config, [])
    assert "estimated_cost_usd" not in exc.value.usage
    assert timing["headers_ms"] <= timing["first_event_ms"] <= timing["first_content_ms"]


def test_known_prices_handle_cache_writes_and_missing_usage():
    from app.features.arena.provider_adapters.common import normalize_usage, usage

    result = normalize_usage({"input_tokens": 100, "output_tokens": 20, "reasoning_tokens": 4,
                              "cached_input_tokens": 30, "cache_write_input_tokens": 20},
                             "openai", "gpt-6.2-astra")
    assert result["estimated_cost_usd"] == pytest.approx(
        (50 * 8 + 30 * .4 + 20 * 8 * 1.25 + 20 * 40) / 1_000_000)
    assert "estimated_cost_usd" not in usage({"usage": {"input_tokens": 100}}, "gpt-6.2-astra")
    assert "estimated_cost_usd" not in usage(
        {"usage": {"input_tokens": 100, "output_tokens": 20}}, "gpt-6.2-astra")


@pytest.mark.parametrize("provider,workspace,expected", [
    ("anthropic", "wrkspc_test", "wrkspc_test"), ("anthropic", "", None), ("baze", "wrkspc_test", None),
])
def test_workspace_header_is_sent_only_to_anthropic(monkeypatch, provider, workspace, expected):
    seen = []

    def handler(request):
        seen.append(request.headers.get("anthropic-workspace-id"))
        return httpx.Response(401)
    config = setup(monkeypatch, "anthropic", handler)
    monkeypatch.setenv("BAZE_API_KEY", "secret-key")
    monkeypatch.setenv("ANTHROPIC_WORKSPACE_ID", workspace)
    with pytest.raises(providers.ProviderInterrupted, match="provider_auth"):
        invoke({**config, "provider": provider}, [])
    assert seen == [expected]


@pytest.mark.parametrize("flag,host", [("1", "aiplatform.googleapis.com"), ("0", "generativelanguage.googleapis.com")])
def test_gemini_key_is_sent_to_the_configured_host(monkeypatch, flag, host):
    seen = []

    def handler(request):
        seen.append((request.url.host, request.headers["x-goog-api-key"]))
        return httpx.Response(401)
    config = setup(monkeypatch, "google", handler)
    monkeypatch.setenv("GEMINI_USE_VERTEX", flag)
    with pytest.raises(providers.ProviderInterrupted, match="provider_auth"):
        invoke(config, [])
    assert seen == [(host, "secret-key")]


def test_claude_thinking_after_a_finished_answer_is_not_awaited(monkeypatch):
    answer = '{"move":"f2e2","lines":[]}'
    config = setup(monkeypatch, "anthropic", lambda request: httpx.Response(200, text=sse(
        {"type": "message_start", "message": {"usage": {"input_tokens": 9, "output_tokens": 1}}},
        {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": answer}},
        {"type": "content_block_stop", "index": 0},
        {"type": "content_block_start", "index": 1, "content_block": {"type": "thinking", "thinking": "Still outputting"}},
        {"type": "message_delta", "delta": {"stop_reason": "refusal"}},
        {"type": "message_stop"})))
    summaries = []
    result = invoke(config, summaries)
    assert result.text == answer and summaries == []
    assert result.usage["input_tokens"] == 9 and result.usage["output_tokens"] is None


def test_meta_uses_the_responses_format_with_its_own_key_and_prices(monkeypatch):
    sent = []
    done = {"type": "response.completed", "response": {
        "status": "completed", "model": "muse-spark-1.3",
        "output": [{"type": "message", "content": [{"type": "output_text", "text": "e2e4"}]}],
        "usage": {"input_tokens": 1_000_000, "output_tokens": 1_000_000,
                  "input_tokens_details": {"cached_tokens": 0}, "output_tokens_details": {"reasoning_tokens": 9}}}}
    thought = {"type": "response.reasoning_summary_text.delta", "output_index": 0, "summary_index": 0, "delta": "Center."}

    def handler(request):
        sent.append(request)
        return httpx.Response(200, text="".join(f"data: {json.dumps(event)}\n\n" for event in (thought, done)))

    original = httpx.AsyncClient
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs))
    monkeypatch.setenv("META_API_KEY", "meta-key")
    monkeypatch.setenv("OPENAI_API_KEY", "openai-key")
    config = {"id": "meta-muse-spark-1.3", "provider": "meta", "api_model_id": "muse-spark-1.3", "reasoning_effort": "medium"}
    seen = []

    async def collect(text):
        seen.append(text)

    result = asyncio.run(providers.request_move(config["id"], "prompt", collect, configuration=config))
    assert str(sent[0].url) == "https://api.meta.ai/v1/responses"
    assert sent[0].headers["authorization"] == "Bearer meta-key"
    assert json.loads(sent[0].content)["reasoning"] == {"effort": "medium", "summary": "concise"}
    assert result.text == "e2e4" and seen == ["Center."] and providers.requests_public_summary(config)
    assert result.usage["estimated_cost_usd"] == pytest.approx(5.5)


def test_vertex_serves_gemini_by_key_and_partners_by_google_login(monkeypatch):
    for name in ("VERTEX_AI_API_KEY", "GOOGLE_CLOUD_PROJECT", "GOOGLE_CLOUD_LOCATION", "VERTEX_PROJECT_ID"):
        monkeypatch.delenv(name, raising=False)
    access, ready = provider_policy.provider_access, provider_policy.provider_configuration
    assert ready("vertex")[1] and access("vertex", "grok-4.7", "medium")[2] == "VERTEX_PROJECT_ID is not configured"
    monkeypatch.setenv("VERTEX_PROJECT_ID", "partner-project")
    assert ready("vertex")[1] is None
    key, endpoint, reason = access("vertex", "grok-4.7", "medium")
    assert (key, reason) == ("partner-project", None) and "/projects/partner-project/" in endpoint
    assert access("vertex", "gemini-3.8-flash", "medium")[2] == "VERTEX_AI_API_KEY is not configured"
    monkeypatch.setenv("VERTEX_AI_API_KEY", "gemini-key")
    monkeypatch.setenv("GOOGLE_CLOUD_PROJECT", "gemini-project")
    key, endpoint, reason = access("vertex", "gemini-3.8-flash", "medium")
    assert (key, reason) == ("gemini-key", None) and "/projects/gemini-project/locations/global/" in endpoint
    assert access("vertex", "llama-4", "medium")[2] == "Unsupported model or reasoning effort"
    runtime = {"id": "x", "provider": "vertex", "reasoning_effort": "medium"}
    assert providers._adapter({**runtime, "api_model_id": "gemini-3.8-flash"}) == "google"
    assert providers._adapter({**runtime, "api_model_id": "grok-4.7"}) == "vertex"
    assert providers.accepts_at_once({**runtime, "api_model_id": "grok-4.7"})
    assert not providers.accepts_at_once({**runtime, "api_model_id": "gemini-3.8-flash"})


def test_refused_payment_is_not_mistaken_for_a_lost_connection():
    with pytest.raises(providers.ProviderInterrupted, match="^provider_quota$"):
        common.check_status(httpx.Response(402))
