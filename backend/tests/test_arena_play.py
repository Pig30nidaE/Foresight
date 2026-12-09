import asyncio
import json

import chess
import httpx
import pytest

from app.features.arena import play as arena
from app.features.arena import providers


START = chess.STARTING_FEN


def run_match(monkeypatch, answers, *, fen=START, moves=(), cap=1, white="white-model", black="black-model"):
    events, reviewed, prompts = [], [], []
    responses = iter(answers)

    async def request(model, prompt, summary, *, max_output_tokens):
        prompts.append(prompt)
        answer = next(responses)
        if isinstance(answer, Exception):
            raise answer
        return providers.ProviderResult(answer, 10, {"input_tokens": 1, "output_tokens": 2, "reasoning_tokens": 0}, model)

    async def emit(kind, ply, data):
        events.append((kind, ply, data))

    def review(ply, board, move):
        reviewed.append((ply, board, move))
        board.clear()  # The callback cannot mutate the game.

    monkeypatch.setattr(providers, "request_move", request)
    result = asyncio.run(arena.play(white, black, fen, list(moves), cap, emit, review))
    return result, events, reviewed, prompts


@pytest.mark.parametrize("fen,uci,san", [
    ("4k3/P7/8/8/8/8/8/4K3 w - - 0 1", "a7a8q", "a8=Q+"),
    ("r3k2r/8/8/8/8/8/8/R3K2R w KQkq - 0 1", "e1g1", "O-O"),
    ("4k3/8/8/3pP3/8/8/8/4K3 w - d6 0 1", "e5d6", "exd6"),
])
def test_special_legal_moves(monkeypatch, fen, uci, san):
    result, events, reviewed, _ = run_match(monkeypatch, [uci], fen=fen)
    move = next(data for kind, _, data in events if kind == "move")
    assert (move["uci"], move["san"]) == (uci, san)
    assert reviewed[0][0] == 1 and reviewed[0][2].uci() == uci
    assert result["status"] in ("limit", "completed")


def test_threefold_uses_opening_history(monkeypatch):
    history = ["g1f3", "g8f6", "f3g1", "f6g8"] * 2
    result, events, _, _ = run_match(monkeypatch, [], moves=history)
    assert result["result"] == "1/2-1/2"
    assert result["reason"] == "threefold_repetition"
    assert events == []


def test_move_count_claim_draw(monkeypatch):
    result, _, _, _ = run_match(monkeypatch, [], fen="4k3/8/8/8/8/8/R7/4K3 w - - 100 51")
    assert result["reason"] == "fifty_moves"
    assert result["result"] == "1/2-1/2"


def test_illegal_then_success_reuses_rejected_answer(monkeypatch):
    result, events, reviewed, prompts = run_match(monkeypatch, ["e2e5", "e2e4"], cap=2)
    assert result["status"] == "limit"
    assert prompts[1].startswith(prompts[0]) and 'last rejected answer (illegal): "e2e5"' in prompts[1]
    assert [data["error"] for kind, _, data in events if kind == "attempt"] == ["illegal", None]
    assert len(reviewed) == 1


def test_multiple_invalid_answers_reach_call_limit_without_forfeit(monkeypatch):
    result, events, reviewed, _ = run_match(monkeypatch, ["not a move", "e2e5"], cap=2)
    assert result == {"status": "limit", "result": "*", "reason": "call_limit"}
    assert [data["error"] for kind, _, data in events if kind == "attempt"] == ["format", "illegal"]
    assert not reviewed


def test_multiple_invalid_answers_then_legal_move(monkeypatch):
    result, events, reviewed, prompts = run_match(monkeypatch, ["bad", "e2e5", "e2e4"], cap=3)
    assert result == {"status": "limit", "result": "*", "reason": "call_limit"}
    assert [data["error"] for kind, _, data in events if kind == "attempt"] == ["format", "illegal", None]
    assert [data["answer_number"] for kind, _, data in events if kind == "attempt"] == [1, 2, 3]
    assert 'last rejected answer (illegal): "e2e5"' in prompts[2]
    assert len(reviewed) == 1


def test_retries_and_later_turns_only_receive_own_bounded_public_context(monkeypatch):
    requests = []
    answers = iter([
        ("e2e5", "A" * 2100),
        ("e2e4", " white retry"),
        ("e7e5", "black private-to-player summary"),
        ("g1f3", "white later"),
    ])

    async def request(model, prompt, summary, *, max_output_tokens):
        requests.append((model, prompt))
        answer, public = next(answers)
        await summary(public)
        return providers.ProviderResult(answer, 1, {}, model)

    async def emit(kind, ply, data):
        pass

    monkeypatch.setattr(providers, "request_move", request)
    result = asyncio.run(arena.play("a", "b", START, [], 4, emit, lambda *args: None))
    assert result["status"] == "limit"
    assert "A" * 2000 in requests[1][1] and "A" * 2001 not in requests[1][1]
    assert '"e2e5"' in requests[1][1]
    assert "white retry" not in requests[2][1] and "A" * 100 not in requests[2][1]
    assert "white retry" not in requests[3][1] and "black private-to-player summary" not in requests[3][1]
    assert "last rejected answer" not in requests[3][1]


def test_plans_are_game_local_per_color_and_can_be_preserved_revised_and_cleared(monkeypatch):
    answers = [
        "e2e4\nPlan: Control the center", "e7e5\nPlan: Develop safely",
        "g1f3", "b8c6", "f1c4\nPlan: Pressure f7",
        "g8f6", "d2d3\nPlan: -", "f8c5", "b1c3",
    ]
    _, events, _, prompts = run_match(monkeypatch, answers, cap=len(answers), white="same", black="same")
    plans = [data["plan"] for kind, _, data in events if kind == "move"]
    assert plans == ["Control the center", "Develop safely", "Control the center", "Develop safely",
                     "Pressure f7", "Develop safely", None, "Develop safely", None]
    assert "Control the center" not in prompts[1]
    assert "Control the center" in prompts[2] and "Develop safely" not in prompts[2]
    assert "Develop safely" in prompts[3] and "Control the center" not in prompts[3]
    assert "Pressure f7" in prompts[6] and "Control the center" not in prompts[6]
    assert "Your last accepted public plan:" not in prompts[8]
    _, _, _, fresh = run_match(monkeypatch, ["e2e4"], white="same", black="same")
    assert "Your last accepted public plan:" not in fresh[0]


def test_invalid_answers_do_not_update_plan_and_rejection_is_bounded(monkeypatch):
    answers = ["e2e4\nPlan: First goal", "e7e5", "g1f5\nPlan: Failed goal",
               "g1f3 extra", "x" * 2100, "g1f3"]
    _, events, _, prompts = run_match(monkeypatch, answers, cap=len(answers))
    attempts = [data["error"] for kind, _, data in events if kind == "attempt"]
    assert attempts == [None, None, "illegal", "format", "format", None]
    assert "First goal" in prompts[3] and "Failed goal" in prompts[3]
    assert "First goal" in prompts[5] and "Failed goal" not in prompts[5]
    assert "x" * 2000 in prompts[5] and "x" * 2001 not in prompts[5]
    assert [data["plan"] for kind, _, data in events if kind == "move"] == ["First goal", None, "First goal"]


@pytest.mark.parametrize("answer", [
    "e2e4 e4", "e4", "e2e4\nExplanation: center", "e2e4\nPlan:",
    "e2e4\nPlan: " + "x" * 241, "e2e4\nPlan: goal\nextra",
])
def test_malformed_move_or_plan_is_rejected(monkeypatch, answer):
    _, events, reviewed, _ = run_match(monkeypatch, [answer], cap=1)
    assert [data["error"] for kind, _, data in events if kind == "attempt"] == ["format"]
    assert not reviewed


def test_same_square_move_is_invalid_not_interruption(monkeypatch):
    result, events, reviewed, _ = run_match(monkeypatch, ["e2e2", "e2e4"], cap=2)
    assert result["status"] == "limit"
    assert [data["error"] for kind, _, data in events if kind == "attempt"] == ["format", None]
    assert len(reviewed) == 1


def test_interruption_is_not_forfeit(monkeypatch):
    result, _, reviewed, _ = run_match(monkeypatch, [providers.ProviderInterrupted("provider stream failed")])
    assert result == {"status": "interrupted", "result": "*", "reason": "provider stream failed"}
    assert not reviewed


def test_cap_stops_before_retry(monkeypatch):
    result, events, _, _ = run_match(monkeypatch, ["e2e5"], cap=1)
    assert result["status"] == "limit"
    assert len([event for event in events if event[0] == "turn"]) == 1


def test_same_position_same_prompt_across_models(monkeypatch):
    _, _, _, first = run_match(monkeypatch, ["e7e5"], moves=["e2e4"])
    _, _, _, second = run_match(monkeypatch, ["e7e5"], moves=["e2e4"])
    assert first == second and "e2e4" in first[0]


def test_provider_uses_completed_public_output_without_summary(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    request_data = {}
    completed = {"type": "response.completed", "response": {"status": "completed", "model": "versioned-model", "output": [
        {"type": "reasoning", "encrypted_content": "never exposed"},
        {"type": "message", "content": [{"type": "output_text", "text": "e2e4"}]},
    ], "usage": {"input_tokens": 7, "output_tokens": 3, "output_tokens_details": {"reasoning_tokens": 2}}}}

    async def handler(request):
        request_data.update(json.loads(request.content))
        return httpx.Response(200, content=("data: " + json.dumps(completed) + "\n\n").encode())

    original = httpx.AsyncClient
    monkeypatch.setattr(providers.httpx, "AsyncClient", lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs))
    summaries = []

    async def collect(text):
        summaries.append(text)

    result = asyncio.run(providers.request_move("gpt-6.1-terra", "prompt", collect))
    assert result.text == "e2e4" and result.version == "versioned-model"
    assert result.usage["reasoning_tokens"] == 2 and summaries == []
    assert request_data["reasoning"] == {"effort": "medium", "summary": "auto"}
    assert request_data["service_tier"] == "default" and "tools" not in request_data
    assert request_data["store"] is False
    assert "estimated_cost_usd" not in result.usage


def test_provider_missing_completed_is_interrupted(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    original = httpx.AsyncClient
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text='data: {"type":"response.created"}\n\n'))
    monkeypatch.setattr(providers.httpx, "AsyncClient", lambda **kwargs: original(transport=transport, **kwargs))

    async def collect(text):
        raise AssertionError(text)

    with pytest.raises(providers.ProviderInterrupted):
        asyncio.run(providers.request_move("gpt-6.1-terra", "prompt", collect))


def provider_response(monkeypatch, response):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    original = httpx.AsyncClient
    transport = httpx.MockTransport(lambda request: response)
    monkeypatch.setattr(providers.httpx, "AsyncClient", lambda **kwargs: original(transport=transport, **kwargs))
    summaries = []

    async def collect(text):
        summaries.append(text)

    async def invoke():
        return await providers.request_move("gpt-6.1-terra", "prompt", collect)

    return invoke, summaries


@pytest.mark.parametrize("status,body,reason", [
    (401, {}, "provider_auth"),
    (403, {}, "provider_unavailable"),
    (404, {}, "provider_unavailable"),
    (429, {"error": {"code": "insufficient_quota"}}, "provider_quota"),
    (429, {"error": {"code": "rate_limit_exceeded"}}, "provider_rate_limit"),
    (500, {"secret": "do not expose"}, "provider_stream_interrupted"),
])
def test_provider_http_failure_is_sanitized(monkeypatch, status, body, reason):
    invoke, _ = provider_response(monkeypatch, httpx.Response(status, json=body))
    with pytest.raises(providers.ProviderInterrupted, match="^" + reason + "$"):
        asyncio.run(invoke())


@pytest.mark.parametrize("streamed", [False, True])
def test_only_public_summary_emitted_once(monkeypatch, streamed):
    events = []
    if streamed:
        events.append({"type": "response.reasoning_summary_text.delta", "delta": "public summary"})
    events.append({"type": "response.completed", "response": {
        "status": "completed",
        "output": [
            {"type": "reasoning", "summary": [{"type": "summary_text", "text": "public summary"}],
             "encrypted_content": "private"},
            {"type": "message", "content": [{"type": "output_text", "text": "e2e4"}]},
        ],
    }})
    sse = "".join("data: " + json.dumps(event) + "\n\n" for event in events)
    invoke, summaries = provider_response(monkeypatch, httpx.Response(200, text=sse))
    result = asyncio.run(invoke())
    assert summaries == ["public summary"]
    assert result.usage == {
        "input_tokens": None, "output_tokens": None, "reasoning_tokens": None,
        "summary_delta_events": int(streamed), "summary_done_parts": 0,
        "summary_final_parts": 1, "summary_emitted_chars": len("public summary"),
    }


def test_estimated_cost_counts_cached_input_and_reasoning_once():
    completed = {"usage": {"input_tokens": 1000, "output_tokens": 200,
                           "input_tokens_details": {"cached_tokens": 400},
                           "output_tokens_details": {"reasoning_tokens": 100}}}
    usage = providers._usage(completed, "gpt-6.1-terra")
    assert usage["estimated_cost_usd"] == pytest.approx((600 + 400 * 0.05 + 200 * 5) / 1_000_000)
    assert "estimated_cost_usd" not in providers._usage(completed, "gpt-6.2-sol")
    assert "estimated_cost_usd" not in providers._usage({"usage": {"input_tokens": 100}}, "gpt-6.1-terra")


def test_output_limit_records_usage_without_publishing_partial_answer(monkeypatch):
    event = {"type": "response.incomplete", "response": {"incomplete_details": {"reason": "max_output_tokens"},
             "usage": {"input_tokens": 23, "output_tokens": 8192}}}
    invoke, _ = provider_response(monkeypatch, httpx.Response(200, text="data: " + json.dumps(event) + "\n\n"))
    with pytest.raises(providers.OutputBudgetExceeded) as exc:
        asyncio.run(invoke())
    assert exc.value.usage["output_tokens"] == 8192


def summary_events(monkeypatch, events, output, *, incomplete=False):
    response = {"output": output}
    if incomplete:
        response["incomplete_details"] = {"reason": "max_output_tokens"}
    else:
        response["status"] = "completed"
        response["output"].append({"type": "message", "content": [{"type": "output_text", "text": "e2e4"}]})
    events = events + [{"type": "response.incomplete" if incomplete else "response.completed", "response": response}]
    sse = "".join("data: " + json.dumps(event) + "\n\n" for event in events)
    return provider_response(monkeypatch, httpx.Response(200, text=sse))


def test_summary_streamed_part_and_snapshot_fallback_stay_separate(monkeypatch):
    events = [
        {"type": "response.reasoning_summary_text.delta", "sequence_number": 1,
         "output_index": 0, "summary_index": 0, "delta": "First"},
        {"type": "response.reasoning_summary_text.delta", "sequence_number": 1,
         "output_index": 0, "summary_index": 0, "delta": "First"},
        {"type": "response.reasoning_summary_text.delta", "sequence_number": 2,
         "output_index": 0, "summary_index": 1, "delta": "Second"},
    ]
    output = [{"type": "reasoning", "summary": [
        {"type": "summary_text", "text": "First extended"},
        {"type": "summary_text", "text": "Second complete"},
        {"type": "summary_text", "text": "Third fallback"},
    ]}]
    invoke, summaries = summary_events(monkeypatch, events, output)
    result = asyncio.run(invoke())
    assert "".join(summaries) == "First extended\n\nSecond complete\n\nThird fallback"
    assert result.usage["summary_delta_events"] == 2
    assert result.usage["summary_final_parts"] == 3
    assert result.usage["summary_done_parts"] == 0
    assert result.usage["summary_emitted_chars"] == len("".join(summaries))


def test_summary_done_and_item_snapshots_are_deduplicated_across_items(monkeypatch):
    item = {"type": "reasoning", "id": "r0", "summary": [{"type": "summary_text", "text": "Alpha"}]}
    events = [
        {"type": "response.output_item.added", "output_index": 0, "item": item},
        {"type": "response.reasoning_summary_text.done", "item_id": "r0", "summary_index": 0, "text": "Alpha"},
        {"type": "response.reasoning_summary_part.done", "output_index": 0, "summary_index": 0,
         "part": {"type": "summary_text", "text": "Alpha"}},
        {"type": "response.output_item.done", "output_index": 0, "item": item},
        {"type": "response.reasoning_summary_part.added", "output_index": 1, "summary_index": 0,
         "part": {"type": "summary_text", "text": ""}},
        {"type": "response.reasoning_summary_part.done", "output_index": 1, "summary_index": 0,
         "part": {"type": "summary_text", "text": "Beta"}},
    ]
    invoke, summaries = summary_events(monkeypatch, events, [
        item, {"type": "reasoning", "summary": [{"type": "summary_text", "text": "Beta"}]},
    ])
    result = asyncio.run(invoke())
    assert "".join(summaries) == "Alpha\n\nBeta"
    assert result.usage["summary_delta_events"] == 0
    assert result.usage["summary_done_parts"] == 2
    assert result.usage["summary_final_parts"] == 2


@pytest.mark.parametrize("incomplete", [False, True])
def test_summary_private_and_empty_parts_are_not_published(monkeypatch, incomplete):
    events = [
        {"type": "response.reasoning_summary_part.done", "output_index": 0, "summary_index": 0,
         "part": {"type": "summary_text", "text": ""}},
        {"type": "response.output_item.done", "output_index": 1,
         "item": {"type": "message", "summary": [{"type": "summary_text", "text": "not summary"}]}},
    ]
    output = [{"type": "reasoning", "encrypted_content": "private", "content": [{"text": "private"}],
               "summary": [{"type": "summary_text", "text": ""}, {"type": "other", "text": "private"}]}]
    invoke, summaries = summary_events(monkeypatch, events, output, incomplete=incomplete)
    if incomplete:
        with pytest.raises(providers.OutputBudgetExceeded) as exc:
            asyncio.run(invoke())
        usage = exc.value.usage
    else:
        usage = asyncio.run(invoke()).usage
    assert summaries == []
    assert {key: usage[key] for key in ("summary_delta_events", "summary_done_parts",
                                        "summary_final_parts", "summary_emitted_chars")} == {
        "summary_delta_events": 0, "summary_done_parts": 0,
        "summary_final_parts": 0, "summary_emitted_chars": 0,
    }


def test_incomplete_response_publishes_public_snapshot_and_records_provenance(monkeypatch):
    events = [{"type": "response.reasoning_summary_text.done", "output_index": 0,
               "summary_index": 0, "text": "Known"}]
    output = [{"type": "reasoning", "summary": [
        {"type": "summary_text", "text": "Known"}, {"type": "summary_text", "text": "Fallback"},
    ]}]
    invoke, summaries = summary_events(monkeypatch, events, output, incomplete=True)
    with pytest.raises(providers.OutputBudgetExceeded) as exc:
        asyncio.run(invoke())
    assert "".join(summaries) == "Known\n\nFallback"
    assert exc.value.usage["summary_done_parts"] == 1
    assert exc.value.usage["summary_final_parts"] == 2
    assert exc.value.usage["summary_emitted_chars"] == len("Known\n\nFallback")


@pytest.mark.parametrize("fen,reason,result", [
    ("7k/5Q2/6K1/8/8/8/8/8 b - - 0 1", "stalemate", "1/2-1/2"),
    ("7k/6Q1/6K1/8/8/8/8/8 b - - 0 1", "checkmate", "1-0"),
    ("7k/8/8/8/8/8/8/K7 w - - 0 1", "insufficient_material", "1/2-1/2"),
])
def test_finished_position_never_calls_provider(monkeypatch, fen, reason, result):
    outcome, events, _, _ = run_match(monkeypatch, [], fen=fen)
    assert outcome == {"status": "completed", "reason": reason, "result": result}
    assert not events


@pytest.mark.parametrize("cap,answers,status", [
    (1, ["limit"], "limit"),
    (100, ["limit", "limit"], "interrupted"),
    (100, ["limit", "d8h4"], "completed"),
    (100, ["e2e5", "limit", "d8h4"], "completed"),
])
def test_truncation_retries_same_position_within_call_budget(monkeypatch, cap, answers, status):
    requests, moves, records = [], [], []
    replies = iter(answers)
    async def send(model, prompt, summary, *, max_output_tokens):
        requests.append((prompt, max_output_tokens))
        reply = next(replies)
        if reply == "limit":
            raise providers.OutputBudgetExceeded({"usage": {"output_tokens": max_output_tokens}}, model, 200)
        return providers.ProviderResult(reply, 4, {}, model)
    async def emit(kind, ply, data):
        if kind == "attempt":
            records.append(data)
    monkeypatch.setattr(providers, "request_move", send)
    outcome = asyncio.run(arena.play("terra", "luna", START, ["f2f3", "e7e5", "g2g4"], cap,
                                     emit, lambda ply, board, move: moves.append(move.uci())))
    assert outcome["status"] == status and len(requests) == len(answers)
    for i, answer in enumerate(answers):
        if answer == "limit":
            assert records[i]["answer_number"] is None and records[i]["usage"]["output_tokens"] == requests[i][1]
            if i + 1 < len(answers):
                assert requests[i + 1][0] == requests[i][0] and requests[i + 1][1] > requests[i][1]
    assert moves == (["d8h4"] if status == "completed" else [])
    assert outcome["result"] == ("0-1" if moves else "*")


def test_timed_opening_retries_and_both_clocks(monkeypatch):
    now = [0.0]
    events, prompts = [], []
    replies = iter([("e7e4", 1.0), ("e7e5", 2.0), ("e2e4", 3.0)])

    async def request(model, prompt, summary, *, max_output_tokens, total_timeout):
        assert total_timeout is None
        prompts.append(prompt)
        answer, elapsed = next(replies)
        now[0] += elapsed
        return providers.ProviderResult(answer, 0, {}, model)

    async def emit(kind, ply, data):
        events.append((kind, ply, data))
        now[0] += 10  # Database writes do not consume either clock.

    monkeypatch.setattr(arena, "monotonic", lambda: now[0])
    monkeypatch.setattr(providers, "request_move", request)
    result = asyncio.run(arena.play("w", "b", START, ["g1f3"], 3, emit, lambda *args: None,
                                   time_control={"initial_ms": 900000, "increment_ms": 0}))
    turns = [data for kind, _, data in events if kind == "turn"]
    attempts = [data for kind, _, data in events if kind == "attempt"]
    assert [turn["color"] for turn in turns] == ["black", "black", "white"]
    assert [turn["clock_ms"] for turn in turns] == [
        {"white": 900000, "black": 900000}, {"white": 900000, "black": 899000},
        {"white": 900000, "black": 897000}]
    assert [item["clock_ms"] for item in attempts] == [
        {"white": 900000, "black": 899000}, {"white": 900000, "black": 897000},
        {"white": 897000, "black": 897000}]
    assert "Clock(s): you=899.000 opp=900.000 inc=0" in prompts[1]
    assert result == {"status": "limit", "result": "*", "reason": "call_limit",
                      "clock_ms": {"white": 897000, "black": 897000}}


@pytest.mark.parametrize("fen,reason,result", [
    (START, "time_forfeit", "0-1"),
    ("4k3/8/8/8/8/8/R7/4K3 w - - 0 1", "time_insufficient_material", "1/2-1/2"),
    ("4k3/r7/8/8/8/8/8/4K3 b - - 0 1", "time_insufficient_material", "1/2-1/2"),
])
def test_late_response_cannot_become_move(monkeypatch, fen, reason, result):
    now, events, moves = [0.0], [], []

    async def request(model, prompt, summary, **kwargs):
        now[0] += 2
        return providers.ProviderResult("e2e4", 2000, {}, model)

    async def emit(kind, ply, data):
        events.append((kind, data))

    monkeypatch.setattr(arena, "monotonic", lambda: now[0])
    monkeypatch.setattr(providers, "request_move", request)
    outcome = asyncio.run(arena.play("w", "b", fen, [], 2, emit, lambda *args: moves.append(args),
                                    time_control={"initial_ms": 1000, "increment_ms": 0}))
    color = "black" if " b " in fen else "white"
    assert outcome["reason"] == reason and outcome["result"] == result
    assert outcome["flagged_color"] == color and outcome["clock_ms"][color] == 0
    assert [kind for kind, _ in events] == ["turn", "attempt"]
    assert events[-1][1]["flagged_color"] == color
    assert not moves


def test_silent_request_is_cancelled_on_flag(monkeypatch):
    events, cancelled = [], []

    async def request(*args, **kwargs):
        try:
            await asyncio.Event().wait()
        finally:
            cancelled.append(True)

    async def emit(kind, ply, data):
        events.append((kind, data))

    monkeypatch.setattr(providers, "request_move", request)
    outcome = asyncio.run(arena.play("w", "b", START, [], 2, emit, lambda *args: None,
                                    time_control={"initial_ms": 5, "increment_ms": 0}))
    assert cancelled and outcome["reason"] == "time_forfeit"
    assert [kind for kind, _ in events] == ["turn", "attempt"]
    assert "usage" not in events[-1][1]


def test_summary_write_time_is_not_charged(monkeypatch):
    now, events = [0.0], []

    async def request(model, prompt, summary, **kwargs):
        now[0] += .2
        await summary("Public")
        now[0] += .3
        return providers.ProviderResult("e2e4", 500, {}, model)

    async def emit(kind, ply, data):
        events.append((kind, data))
        if kind == "summary":
            now[0] += 20

    monkeypatch.setattr(arena, "monotonic", lambda: now[0])
    monkeypatch.setattr(providers, "request_move", request)
    outcome = asyncio.run(arena.play("w", "b", START, [], 1, emit, lambda *args: None,
                                    time_control={"initial_ms": 1000, "increment_ms": 0}))
    assert outcome["reason"] == "call_limit"
    assert outcome["clock_ms"] == {"white": 500, "black": 1000}


def test_timed_provider_failure_is_not_forfeit(monkeypatch):
    async def request(*args, **kwargs):
        raise providers.ProviderInterrupted("provider_timeout")

    async def emit(*args):
        pass

    monkeypatch.setattr(providers, "request_move", request)
    outcome = asyncio.run(arena.play("w", "b", START, [], 1, emit, lambda *args: None,
                                    time_control={"initial_ms": 900000, "increment_ms": 0}))
    assert outcome["reason"] == "provider_timeout"
    assert outcome["status"] == "interrupted" and outcome["result"] == "*"


def test_timed_output_recovery_shares_budget_and_checkmate_takes_priority(monkeypatch):
    now, events, prompts = [0.0], [], []

    async def request(model, prompt, summary, *, max_output_tokens, total_timeout):
        prompts.append((prompt, max_output_tokens))
        now[0] += .25
        if len(prompts) == 1:
            raise providers.OutputBudgetExceeded({"usage": {"output_tokens": max_output_tokens}}, model, 250)
        return providers.ProviderResult("d8h4", 250, {}, model)

    async def emit(kind, ply, data):
        events.append((kind, data))

    monkeypatch.setattr(arena, "monotonic", lambda: now[0])
    monkeypatch.setattr(providers, "request_move", request)
    outcome = asyncio.run(arena.play("w", "b", START, ["f2f3", "e7e5", "g2g4"], 2, emit,
                                    lambda *args: None,
                                    time_control={"initial_ms": 1000, "increment_ms": 0}))
    assert prompts[1][1] == providers.RECOVERY_OUTPUT_TOKENS
    assert "Clock(s): you=0.750 opp=1.000 inc=0" in prompts[1][0]
    assert outcome == {"status": "completed", "result": "0-1", "reason": "checkmate",
                       "clock_ms": {"white": 1000, "black": 500}}
    assert [data["clock_ms"]["black"] for kind, data in events if kind == "attempt"] == [750, 500]
