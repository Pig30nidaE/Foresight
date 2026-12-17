import asyncio
import json

import chess
import httpx
import pytest

from app.features.arena import play, providers
from app.features.arena.provider_adapters import chat_completions
from app.features.arena.provider_adapters.common import OutputBudgetExceeded, ProviderInterrupted


CLIENT = httpx.AsyncClient
CASES = [
    ("groq", "openai/gpt-oss-120b", "GROQ_API_KEY",
     "https://api.groq.com/openai/v1/chat/completions"),
    ("ollama", "kimi-k3.1-pro", "OLLAMA_API_KEY",
     "https://ollama.com/v1/chat/completions"),
    ("nvidia", "nvidia/nemotron-3-ultra-550b-a55b", "NVIDIA_API_KEY",
     "https://integrate.api.nvidia.com/v1/chat/completions"),
    ("vercel", "nvidia/nemotron-3.5-lightning-free", "AI_GATEWAY_API_KEY",
     "https://ai-gateway.vercel.sh/v1/chat/completions"),
    ("cerebras", "qwen-3.8-27b", "CEREBRAS_API_KEY",
     "https://api.cerebras.ai/v1/chat/completions"),
    ("lg", "k-exaone", "EXAONE_API_KEY",
     "https://api.exaone.ai/v1/chat/completions"),
    ("upstage", "solar-pro-4", "UPSTAGE_API_KEY",
     "https://api.upstage.ai/v1/chat/completions"),
    ("baze", "deepseek-v4.1-flash", "BAZE_API_KEY",
     "https://factchat-cloud.mindlogic.ai/v1/gateway/chat/completions/"),
]


def record(value):
    return "data: " + (value if isinstance(value, str) else json.dumps(value)) + "\n\n"


def chunk(content=None, finish=None, **delta):
    if content is not None:
        delta["content"] = content
    return {"choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}


def configure(monkeypatch, case, handler):
    provider, native, key_env, _ = case
    monkeypatch.setenv(key_env, "secret-key")
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: CLIENT(transport=httpx.MockTransport(handler), **kwargs))
    return {"id": "arena-alias", "provider": provider, "api_model_id": native, "reasoning_effort": "high"}


def invoke(config, summaries):
    async def collect(value):
        summaries.append(value)
    return asyncio.run(providers.request_move("arena-alias", "prompt", collect, configuration=config))


@pytest.mark.parametrize("case", CASES, ids=lambda c: c[0])
def test_timing_ignores_role_reasoning_and_heartbeats(monkeypatch, case):
    from app.features.arena.provider_adapters.common import capture_timing

    with capture_timing() as timing:
        class Stream(httpx.AsyncByteStream):
            async def __aiter__(self):
                assert set(timing) == {"headers_ms"}
                yield b": heartbeat\n\n"
                assert "first_event_ms" not in timing
                yield record(chunk(role="assistant", reasoning_content="private")).encode()
                assert "first_event_ms" in timing and "first_content_ms" not in timing
                yield (record(chunk("move", "stop")) + record("[DONE]")).encode()

        config = configure(monkeypatch, case, lambda request: httpx.Response(200, stream=Stream()))
        assert invoke(config, []).text == "move"
    assert timing["headers_ms"] <= timing["first_event_ms"] <= timing["first_content_ms"]


def test_timing_does_not_count_tagged_private_thought(monkeypatch):
    from app.features.arena.provider_adapters.common import capture_timing

    body = record(chunk("<thi")) + record(chunk("nk>private</think>")) + record(chunk(finish="stop")) + record("[DONE]")
    config = configure(monkeypatch, CASES[0], lambda request: httpx.Response(200, text=body))
    with capture_timing() as timing:
        with pytest.raises(ProviderInterrupted):
            invoke(config, [])
    assert "first_event_ms" in timing and "first_content_ms" not in timing


@pytest.mark.parametrize("case", CASES, ids=lambda c: c[0])
def test_payload_private_reasoning_and_usage(monkeypatch, case):
    provider, native, _, url = case
    def handler(request):
        assert str(request.url) == url
        assert request.headers["authorization"] == "Bearer secret-key"
        payload = json.loads(request.content)
        assert payload["model"] == native
        assert payload["messages"] == [{"role": "user", "content": "prompt"}]
        assert payload["stream"] is True
        if provider in ("vercel", "cerebras"):
            assert "stream_options" not in payload
            assert "include_reasoning" not in payload
        else:
            assert payload["stream_options"] == {"include_usage": True}
        assert "tools" not in payload
        assert not {"max_tokens", "max_completion_tokens", "reasoning_budget", "thinking_budget"} & payload.keys()
        if provider == "groq":
            assert payload["include_reasoning"] is False
        elif provider == "nvidia":
            assert payload["chat_template_kwargs"]["enable_thinking"] is True
        elif provider == "vercel":
            assert payload["reasoning"]["exclude"] is True
        elif provider == "cerebras":
            assert payload["reasoning_format"] == "parsed"
            assert "enable_thinking" not in payload and "chat_template_kwargs" not in payload
        usage = {"prompt_tokens": 13, "completion_tokens": 19,
                 "completion_tokens_details": {"reasoning_tokens": 7}}
        if provider == "lg":
            usage = {"prompt_tokens": 13, "completion_tokens": 19, "reasoning_tokens": 7}
            events = [chunk("", role="assistant"), chunk(reasoning_content="private-secret"), chunk("final "),
                      chunk("answer"), chunk(finish="stop"), {"choices": [], "model": "version-1", "usage": usage}]
            body = ("".join(map(record, events)) + record("[DONE]")).encode()

            class FragmentedStream(httpx.AsyncByteStream):
                async def __aiter__(self):
                    for start in range(0, len(body), 11):
                        yield body[start:start + 11]

            return httpx.Response(200, stream=FragmentedStream(), headers={"Content-Type": "text/event-stream"})
        terminal = chunk("answer", "stop", role=None)
        terminal.update(model="version-1", usage=None if provider == "baze" else usage)
        events = [
            chunk("", role="assistant"),
            chunk("final ", role=None, reasoning="private-secret", reasoning_content="private-secret"),
            terminal,
        ]
        if provider == "baze":
            events.append({"choices": [], "model": "version-1", "usage": usage})
        return httpx.Response(200, text=": heartbeat\n\n" + "".join(map(record, events)) + record("[DONE]"))
    config = configure(monkeypatch, case, handler)
    summaries = []
    result = invoke(config, summaries)
    assert result.text == "final answer"
    assert result.version == "version-1"
    assert {key: result.usage[key] for key in ("input_tokens", "output_tokens", "reasoning_tokens")} == {
        "input_tokens": 13, "output_tokens": 19, "reasoning_tokens": 7}
    if provider in ("vercel", "lg"):
        assert result.usage["estimated_cost_usd"] == 0
    else:
        assert "estimated_cost_usd" not in result.usage
    assert summaries == (["private-secret"] if provider in ("ollama", "upstage") else [])
    assert providers.requests_public_summary(config) is (provider in ("ollama", "upstage"))
    assert "private-secret" not in repr(result)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c[0])
@pytest.mark.parametrize("missing", ["key", "identity"])
def test_access_gates_prevent_requests(monkeypatch, case, missing):
    config = configure(monkeypatch, case, lambda request: pytest.fail("unexpected provider call"))
    if missing == "key":
        monkeypatch.delenv(case[2])
    else:
        config["id"] = "other"
    with pytest.raises(ProviderInterrupted, match="provider_unavailable"):
        invoke(config, [])


@pytest.mark.parametrize("case", CASES, ids=lambda c: c[0])
@pytest.mark.parametrize("effort", ["low", "medium", "high"])
def test_effort_mapping(monkeypatch, case, effort):
    def handler(request):
        payload = json.loads(request.content)
        if case[0] == "nvidia":
            assert payload["chat_template_kwargs"] == {"enable_thinking": True, "medium_effort": effort != "high"}
        elif case[0] == "vercel":
            assert payload["reasoning"] == {"effort": effort, "exclude": True}
        elif case[0] == "lg":
            assert payload["reasoning_effort"] == {"low": "low", "medium": "high", "high": "max"}[effort]
        elif case[0] == "baze":
            assert "reasoning_effort" not in payload
        else:
            assert payload["reasoning_effort"] == effort
        return httpx.Response(200, text=record(chunk("ok", "stop")) + record("[DONE]"))
    config = configure(monkeypatch, case, handler)
    config["reasoning_effort"] = effort
    assert invoke(config, []).text == "ok"


@pytest.mark.parametrize("provider", ["lg", "vercel", "baze"])
@pytest.mark.parametrize("first,retry,cap,expected", [
    (("", "length"), ("d8h4", "stop"), 4, "checkmate"),
    (("", "length"), ("", "length"), 4, "invalid_move"),
    (("", "length"), ("d8h5", "stop"), 4, "invalid_move"),
    (("", "length"), ("0000", "stop"), 4, "invalid_move"),
    (("", "length"), ("Qh4# or d8h5", "stop"), 4, "invalid_move"),
    (("", "length"), None, 1, "call_limit"),
    (("d8h5", "stop"), ("Qh4#", "stop"), 4, "checkmate"),
    (("d8h5", "stop"), ("bad", "stop"), 4, "invalid_move"),
])
def test_hosted_retry_keeps_effort_without_cutting_off_completion(monkeypatch, provider, first, retry, cap, expected):
    requests, turns, moves = [], [], []
    responses = iter([first] if retry is None else [first, retry])

    def handler(request):
        payload = json.loads(request.content)
        requests.append(payload)
        text, finish = next(responses)
        event = chunk(text, finish)
        event["usage"] = {"prompt_tokens": 200, "completion_tokens": 32_768 if finish == "length" else 10_006}
        return httpx.Response(200, text=record(event) + record("[DONE]"))

    configuration = configure(monkeypatch, next(case for case in CASES if case[0] == provider), handler)
    configuration["reasoning_effort"] = "low"

    async def emit(kind, ply, data):
        if kind == "turn":
            turns.append(data)
        elif kind == "move":
            moves.append(data["uci"])

    outcome = asyncio.run(play.play(
        "other", "arena-alias", chess.STARTING_FEN, ["f2f3", "e7e5", "g2g4"], cap,
        emit, lambda *_: None, model_settings={"black": configuration},
    ))
    assert outcome["reason"] == expected
    assert outcome["result"] == {"checkmate": "0-1", "invalid_move": "1-0"}.get(expected, "*")
    assert moves == (["d8h4"] if expected == "checkmate" else [])
    assert len(requests) == len(turns) == (1 if retry is None else 2)
    for payload, turn in zip(requests, turns):
        assert "max_completion_tokens" not in payload and "max_tokens" not in payload
        if provider == "vercel":
            assert payload["reasoning"] == {"effort": "low", "exclude": True}
        elif provider == "lg":
            assert payload["reasoning_effort"] == "low"
        else:
            assert "reasoning_effort" not in payload
        assert "Legal moves" not in payload["messages"][0]["content"]


@pytest.mark.parametrize("case", CASES, ids=lambda c: c[0])
def test_length_requires_terminal_sentinel(monkeypatch, case):
    body = record(chunk("partial", "length"))
    config = configure(monkeypatch, case, lambda request: httpx.Response(200, text=body + record("[DONE]")))
    with pytest.raises(OutputBudgetExceeded):
        invoke(config, [])
    config = configure(monkeypatch, case, lambda request: httpx.Response(200, text=body))
    with pytest.raises(ProviderInterrupted, match="provider_stream_interrupted") as exc:
        invoke(config, [])
    assert not isinstance(exc.value, OutputBudgetExceeded)


@pytest.mark.parametrize("case", CASES, ids=lambda c: c[0])
@pytest.mark.parametrize("body", [
    record(chunk("partial")) + record("[DONE]"),
    record(chunk("partial", "stop")),
    record(chunk("partial", "stop")) + 'data: [DONE]',
    record(chunk("<thi")) + record(chunk("nk>secret</think>", "stop")) + record("[DONE]"),
    record(chunk("ok", "tool_calls")) + record("[DONE]"),
    record(chunk("ok", "stop", role="tool")) + record("[DONE]"),
    record(chunk(tool_calls=[{"id": "call", "type": "function"}])) + record("[DONE]"),
    record({"error": {"message": "secret-provider-error"}}) + record("[DONE]"),
    record({"choices": [{"index": 0, "delta": {"content": {"text": "bad"}}, "finish_reason": "stop"}]}) + record("[DONE]"),
    record("not-json") + record("[DONE]"),
    record(chunk("ok", "stop")) + record("[DONE]") + record(chunk("extra", "stop")),
])
def test_incomplete_invalid_and_tagged_streams_fail_closed(monkeypatch, case, body):
    config = configure(monkeypatch, case, lambda request: httpx.Response(200, text=body))
    summaries = []
    with pytest.raises(ProviderInterrupted) as exc:
        invoke(config, summaries)
    assert "secret" not in str(exc.value)
    assert summaries == []


@pytest.mark.parametrize("case", CASES, ids=lambda c: c[0])
@pytest.mark.parametrize("status,reason", [(401, "provider_auth"), (403, "provider_unavailable"),
                                          (429, "provider_rate_limit"), (302, "provider_stream_interrupted"),
                                          (500, "provider_stream_interrupted")])
def test_http_failures_sanitized(monkeypatch, case, status, reason):
    config = configure(monkeypatch, case, lambda request: httpx.Response(status, text="secret-provider-body"))
    with pytest.raises(ProviderInterrupted, match=reason) as exc:
        invoke(config, [])
    assert "secret-provider-body" not in str(exc.value)


@pytest.mark.parametrize("error_type,reason", [
    ("customer_verification_required", "provider_verification_required"),
    ("permission_denied", "provider_unavailable"),
])
def test_vercel_distinguishes_payment_verification_from_other_forbidden_responses(monkeypatch, error_type, reason):
    case = next(case for case in CASES if case[0] == "vercel")
    config = configure(monkeypatch, case, lambda request: httpx.Response(
        403, json={"error": {"type": error_type, "message": "private dashboard URL"}}))
    with pytest.raises(ProviderInterrupted, match=f"^{reason}$"):
        invoke(config, [])


@pytest.mark.parametrize("native", ["google/gemma-4-31B-it", "gpt-audio-1.5", "claude-haiku-4-5-20251001"])
def test_baze_chat_handles_non_native_models_with_supported_controls(monkeypatch, native):
    case = ("baze", native, "BAZE_API_KEY", CASES[-1][3])
    def handler(request):
        assert str(request.url) == case[3]
        assert request.headers["authorization"] == "Bearer secret-key"
        payload = json.loads(request.content)
        assert payload["model"] == native
        assert "reasoning_effort" not in payload
        return httpx.Response(200, text=record(chunk("e2e4", "stop")) + record("[DONE]"))

    config = configure(monkeypatch, case, handler)
    assert not providers.requests_public_summary(config)
    assert invoke(config, []).text == "e2e4"


@pytest.mark.parametrize("native", [
    "deepseek-v4.1-flash", "qwen3.8-flash", "glm-5.3-flash", "kimi-k3.1-pro",
    "google/gemma-4-31B-it", "sonar-reasoning-pro", "solar-pro4", "seed-2-0-pro-260328",
    "muse-spark-1.3", "claude-haiku-4-5-20251001", "gpt-audio-1.5",
])
def test_gateway_chat_uses_public_answer_not_hidden_thoughts(monkeypatch, native):
    case = ("baze", native, "BAZE_API_KEY", CASES[-1][3])
    events = []

    def handler(request):
        prompt = json.loads(request.content)["messages"][0]["content"]
        assert '"comment"' in prompt and '"lines"' in prompt
        body = record(chunk(reasoning_content="private")) + record(chunk("<think>private</think>"))
        body += record(chunk('{"move":"e2e4","lines":[["e2e4","e7e5"]],'))
        return httpx.Response(200, text=body + record(chunk('"comment":"Center"}', "stop")) + record("[DONE]"))

    async def emit(kind, ply, data):
        events.append((kind, data))

    config = configure(monkeypatch, case, handler)
    asyncio.run(play.play("arena-alias", "other", chess.STARTING_FEN, [], 1, emit, lambda *_: None,
                          model_settings={"white": config}))
    assert [kind for kind, _ in events] == ["turn", "attempt", "move"]
    assert events[1][1]["analysis"] == {"lines": [["e2e4", "e7e5"]], "comment": "Center"}
    assert events[2][1]["uci"] == "e2e4" and "private" not in repr(events)


def test_baze_discards_complete_sonar_thought_without_publishing_it(monkeypatch):
    case = ("baze", "sonar-reasoning-pro", "BAZE_API_KEY", CASES[-1][3])
    body = record(chunk("<thi")) + record(chunk("nk>private-secret</think>")) + record(chunk("e2e4", "stop")) + record("[DONE]")
    summaries = []
    result = invoke(configure(monkeypatch, case, lambda request: httpx.Response(200, text=body)), summaries)
    assert result.text == "e2e4" and summaries == [] and "private-secret" not in repr(result)


@pytest.mark.parametrize("body,reason", [
    (record(chunk("<think>private-secret", "stop")) + record("[DONE]"), "provider_stream_interrupted"),
    (record(chunk("<think>private-secret</think>\n", "stop")) + record("[DONE]"), "provider_incomplete"),
    (record(chunk(finish="stop", refusal="private-secret")) + record("[DONE]"), "provider_refusal"),
])
def test_baze_chat_does_not_turn_hidden_or_refused_output_into_a_move(monkeypatch, body, reason):
    config = configure(monkeypatch, CASES[-1], lambda request: httpx.Response(200, text=body))
    with pytest.raises(ProviderInterrupted, match=f"^{reason}$"):
        invoke(config, [])


def test_baze_length_interrupt_during_private_thought_preserves_retry_reason(monkeypatch):
    event = chunk("<think>private-secret", "length")
    event["usage"] = {"prompt_tokens": 10, "completion_tokens": 12}
    config = configure(monkeypatch, CASES[-1], lambda request: httpx.Response(
        200, text=record(event) + record("[DONE]")))
    with pytest.raises(OutputBudgetExceeded, match="^provider_output_limit$") as exc:
        invoke(config, [])
    assert exc.value.usage["output_tokens"] == 12


def test_midstream_failure_never_returns_partial_content(monkeypatch):
    class InterruptedStream(httpx.AsyncByteStream):
        async def __aiter__(self):
            yield record(chunk("partial")).encode()
            raise httpx.ReadError("secret-stream-detail")
    config = configure(monkeypatch, CASES[0], lambda request: httpx.Response(200, stream=InterruptedStream()))
    summaries = []
    with pytest.raises(ProviderInterrupted, match="provider_stream_interrupted") as exc:
        invoke(config, summaries)
    assert "secret-stream-detail" not in str(exc.value)
    assert summaries == []


def test_network_failure_and_groq_usage(monkeypatch):
    def fail(request):
        raise httpx.ReadError("secret-network-detail", request=request)
    config = configure(monkeypatch, CASES[0], fail)
    with pytest.raises(ProviderInterrupted, match="provider_stream_interrupted") as exc:
        invoke(config, [])
    assert "secret-network-detail" not in str(exc.value)
    usage = {"prompt_tokens": 5, "completion_tokens": 8, "completion_tokens_details": {"reasoning_tokens": 3}}
    body = record(chunk("ok", "stop")) + record({"choices": [], "x_groq": {"usage": usage}}) + record("[DONE]")
    config = configure(monkeypatch, CASES[0], lambda request: httpx.Response(200, text=body))
    assert invoke(config, []).usage == {"input_tokens": 5, "output_tokens": 8, "reasoning_tokens": 3}


def test_truncated_groq_usage_preserves_cache_cost_and_rejects_conflicting_reasoning(monkeypatch):
    usage = {"prompt_tokens": 100, "completion_tokens": 20,
             "prompt_tokens_details": {"cached_tokens": 40},
             "completion_tokens_details": {"reasoning_tokens": 25}}
    terminal = chunk("partial", "length")
    terminal["usage"] = usage
    config = configure(monkeypatch, CASES[0], lambda request: httpx.Response(
        200, text=record(terminal) + record("[DONE]")))
    with pytest.raises(OutputBudgetExceeded) as exc:
        invoke(config, [])
    assert exc.value.usage["reasoning_tokens"] is None
    assert exc.value.usage["cached_input_tokens"] == 40
    assert exc.value.usage["estimated_cost_usd"] == pytest.approx(
        (60 * .33 + 40 * .17 + 20 * .71) / 1_000_000)


def test_worker_reserves_per_provider_and_observes_daily_quota(monkeypatch):
    calls = []
    started = asyncio.Event()
    finish = asyncio.Event()

    async def handler(request):
        calls.append(request.url.host)
        started.set()
        await finish.wait()
        return httpx.Response(200, headers={"x-ratelimit-remaining-requests": "0",
                                            "x-ratelimit-reset-requests": "20m"},
                              text=record(chunk("ok", "stop")) + record("[DONE]"))

    config = configure(monkeypatch, CASES[0], handler)

    async def scenario():
        async with providers.worker_session():
            async def first():
                await providers.wait_for_capacity(config, 10)
                return await providers.request_move("arena-alias", "prompt", None, configuration=config)

            first_call = asyncio.create_task(first())
            await started.wait()
            second = asyncio.create_task(providers.wait_for_capacity(config, 10))
            await asyncio.sleep(0)
            assert not second.done()
            finish.set()
            assert (await first_call).text == "ok"
            with pytest.raises(ProviderInterrupted, match="^provider_quota$"):
                await second
            assert len(calls) == 1

    asyncio.run(scenario())


def test_worker_rate_limit_cooldown_is_bounded_and_not_retried(monkeypatch):
    calls = []
    def handler(request):
        calls.append(request)
        return httpx.Response(429, headers={"retry-after": "90"})

    config = configure(monkeypatch, CASES[5], handler)

    async def scenario():
        async with providers.worker_session():
            await providers.wait_for_capacity(config, 10)
            with pytest.raises(ProviderInterrupted, match="^provider_rate_limit$"):
                await providers.request_move("arena-alias", "prompt", None, configuration=config)
            with pytest.raises(ProviderInterrupted, match="^provider_rate_limit$"):
                await providers.wait_for_capacity(config, 10)
            assert len(calls) == 1

    asyncio.run(scenario())


VERTEX = "https://{host}/v1/projects/my-project/locations/{place}"


@pytest.mark.parametrize("native,url,effort,summaries,output", [
    ("grok-4.7", VERTEX.format(host="aiplatform.googleapis.com", place="global") + "/endpoints/openapi/chat/completions",
     "high", ["Develop."], 822),
    ("mistral-medium-3", VERTEX.format(host="europe-west4-aiplatform.googleapis.com", place="europe-west4")
     + "/publishers/mistralai/models/mistral-medium-3:streamRawPredict", None, [], 9),
])
def test_vertex_uses_google_login_and_counts_grok_reasoning(monkeypatch, native, url, effort, summaries, output):
    from app.features.arena.provider_adapters import vertex

    def handler(request):
        payload = json.loads(request.content)
        assert str(request.url) == url and request.headers["authorization"] == "Bearer short-lived"
        assert payload["model"] == ("xai/grok-4.7" if effort else native)
        assert payload.get("reasoning_effort") == effort and payload["stream_options"] == {"include_usage": True}
        usage = {"prompt_tokens": 1355, "completion_tokens": 9, "total_tokens": 1364}
        if effort:
            usage.update(total_tokens=2177, completion_tokens_details={"reasoning_tokens": 813})
        return httpx.Response(200, text=": keepalive\n\n" + record(chunk(reasoning_content="Develop."))
                              + record(chunk("e7e5", "stop")) + record({"choices": [], "usage": usage}) + record("[DONE]"))

    config = configure(monkeypatch, ("vertex", native, "VERTEX_PROJECT_ID", url), handler)
    monkeypatch.setenv("VERTEX_PROJECT_ID", "my-project")
    monkeypatch.setattr(vertex, "_access_token", lambda: "short-lived")
    seen = []
    result = invoke(config, seen)
    assert result.text == "e7e5" and seen == summaries and result.usage["output_tokens"] == output
    assert providers.requests_public_summary(config) is bool(effort)


def test_vertex_renews_the_token_and_reports_a_missing_login(monkeypatch):
    import google.auth
    from google.auth.exceptions import DefaultCredentialsError
    from app.features.arena.provider_adapters import vertex

    class Credentials:
        valid, token, renewals = False, None, 0

        def refresh(self, _):
            self.renewals += 1
            self.valid, self.token = True, f"token-{self.renewals}"

    login = Credentials()
    monkeypatch.setattr(vertex, "_credentials", None)
    monkeypatch.setattr(google.auth, "default", lambda scopes: (login, None))
    assert [vertex._access_token(), vertex._access_token()] == ["token-1", "token-1"]
    login.valid = False
    assert vertex._access_token() == "token-2"

    def missing(scopes):
        raise DefaultCredentialsError("no login")
    monkeypatch.setattr(vertex, "_credentials", None)
    monkeypatch.setattr(google.auth, "default", missing)
    config = configure(monkeypatch, ("vertex", "grok-4.7", "VERTEX_PROJECT_ID", ""), lambda request: pytest.fail("sent"))
    with pytest.raises(ProviderInterrupted, match="^provider_auth$"):
        invoke(config, [])


def test_vertex_rejects_models_of_other_publishers(monkeypatch):
    from app.features.arena.provider_policy import provider_access
    monkeypatch.setenv("VERTEX_PROJECT_ID", "my-project")
    assert provider_access("vertex", "codestral-2", "medium")[2] == "Unsupported model or reasoning effort"


@pytest.mark.parametrize("provider,model,effort,expected", [
    ("baze", "qwen4-max", "medium", {"enable_thinking": True, "thinking_budget": 16_384}),
    ("baze", "qwen4-max", "high", {"enable_thinking": True, "reasoning_effort": "high"}),
    ("ollama", "kimi-k3.1-pro", "medium", {"reasoning_effort": "medium"}),
    ("ollama", "glm-5.4", "medium", {"reasoning_effort": "high"}),
    ("ollama", "glm-5.4", "low", {"reasoning_effort": "low"}),
    ("ollama", "deepseek-v4.1-flash:1214", "medium", {"reasoning_effort": "high"}),
])
def test_medium_maps_to_what_each_model_supports(provider, model, effort, expected):
    payload = chat_completions._payload(provider, model, "prompt", effort)
    assert {key: value for key, value in payload.items()
            if key not in ("model", "messages", "stream", "stream_options")} == expected


def test_baze_qwen4_shows_its_reasoning(monkeypatch):
    def handler(request):
        return httpx.Response(200, text=record(chunk(reasoning_content="Develop.")) + record(chunk("g8f6", "stop"))
                              + record("[DONE]"))
    config = configure(monkeypatch, ("baze", "qwen4-max", "BAZE_API_KEY", ""), handler)
    seen = []
    assert invoke(config, seen).text == "g8f6" and seen == ["Develop."]
    assert providers.requests_public_summary(config)
