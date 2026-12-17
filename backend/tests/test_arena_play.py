import asyncio
import json
import re

import chess
import httpx
import pytest

from app.features.arena import play as arena
from app.features.arena import providers
from app.features.arena.provider_adapters import openai


START = chess.STARTING_FEN
START_PIECES = """White pieces: Ke1, Qd1, Ra1, Rh1, Bc1, Bf1, Nb1, Ng1, pawns a2 b2 c2 d2 e2 f2 g2 h2
Black pieces: Ke8, Qd8, Ra8, Rh8, Bc8, Bf8, Nb8, Ng8, pawns a7 b7 c7 d7 e7 f7 g7 h7
To move: White
Castling rights: White O-O and O-O-O, Black O-O and O-O-O
Half-moves since the last capture or pawn move: 0
"""


def run_match(monkeypatch, answers, *, fen=START, moves=(), cap=1, white="white-model", black="black-model",
              position_only=False, variant=arena.DEFAULT_VARIANT):
    events, reviewed, prompts = [], [], []
    responses = iter(answers)

    async def request(model, prompt, summary, *, total_timeout):
        prompts.append(prompt)
        answer = next(responses)
        if isinstance(answer, Exception):
            raise answer
        if isinstance(answer, providers.ProviderResult):
            return answer
        return providers.ProviderResult(answer, 10, {"input_tokens": 1, "output_tokens": 2, "reasoning_tokens": 0}, model)

    async def emit(kind, ply, data):
        events.append((kind, ply, data))

    def review(ply, board, move):
        reviewed.append((ply, board, move))
        board.clear()  # The callback cannot mutate the game.

    monkeypatch.setattr(providers, "request_move", request)
    result = asyncio.run(arena.play(white, black, fen, list(moves), cap, emit, review,
                                    position_only=position_only, prompt_variant=variant))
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


@pytest.mark.parametrize("variant", ["baseline", "uci", "mixed", "san", "visual"])
@pytest.mark.parametrize("moves,color,result", [([], "white", "0-1"), (["e2e4"], "black", "1-0")])
def test_resignation_is_a_completed_game_without_a_move(monkeypatch, variant, moves, color, result):
    outcome, events, reviewed, prompts = run_match(monkeypatch, [" \nGG\t"], moves=moves, variant=variant)
    assert outcome == {"status": "completed", "result": result, "reason": "resignation", "resigned_color": color}
    assert [kind for kind, _, _ in events] == ["turn", "attempt"]
    attempt = events[-1][2]
    assert attempt["resigned"] is True and attempt["error"] is None
    assert attempt["usage"]["output_tokens"] == 2 and not reviewed
    assert "- Resignation is allowed." in prompts[0] and "To resign: " in prompts[0]


@pytest.mark.parametrize("answer", ['{"move":"GG"}', '{"move":"GG","comment":"I resign"}'])
def test_structured_resignation_and_retry(monkeypatch, answer):
    outcome, events, reviewed, prompts = run_match(monkeypatch, ["bad", answer], cap=2, variant="visual")
    assert outcome["reason"] == "resignation"
    attempts = [data for kind, _, data in events if kind == "attempt"]
    assert [a["error"] for a in attempts] == ["format", None]
    assert attempts[1]["resigned"] and len(prompts) == 2 and not reviewed
    assert all('{"move":"GG"}' in prompt for prompt in prompts)


@pytest.mark.parametrize("answer", ["gg", "`GG`", "GG!", "I resign: GG", "GG\nGood game",
                                    '{"comment":"GG","move":"e2e4"}',
                                    '{"move":"GG","move":"e2e4"}', '{"move":" GG "}',
                                    '```json\n{"move":"GG"}\n```'])
def test_resignation_requires_an_explicit_answer(monkeypatch, answer):
    outcome, events, _, _ = run_match(monkeypatch, [answer], variant="visual")
    assert outcome["reason"] != "resignation"
    assert not any(data.get("resigned") for kind, _, data in events if kind == "attempt")


@pytest.mark.parametrize("variant,answer", [("baseline", '{"move":"GG"}'), ("baseline", "GG"),
                                          ("visual", "GG"), ("visual", '{"move":"GG"}')])
def test_position_only_rejects_resignation(monkeypatch, variant, answer):
    outcome, events, reviewed, prompts = run_match(monkeypatch, [answer], position_only=True, variant=variant)
    assert outcome["reason"] == "call_limit" and not reviewed
    assert events[-1][2]["error"] == "format"
    assert "resign" not in prompts[0] and "GG" not in prompts[0]


@pytest.mark.parametrize("variant", ["baseline", "uci", "mixed", "san", "visual"])
def test_gateway_structured_resignation_on_retry(monkeypatch, variant):
    settings = {
        "white": {"id": "direct", "provider": "openai", "api_model_id": "gpt", "reasoning_effort": "medium"},
        "black": {"id": "gateway", "provider": "baze", "api_model_id": "gpt", "reasoning_effort": "medium"},
    }
    prompts, events = [], []
    answers = iter(["bad", '{"move":"GG"}'])

    async def request(model, prompt, summary, *, configuration, total_timeout):
        prompts.append(prompt)
        return providers.ProviderResult(next(answers), 1, {"input_tokens": 1, "output_tokens": 2}, model)

    async def emit(kind, ply, data):
        events.append((kind, ply, data))

    monkeypatch.setattr(providers, "request_move", request)
    outcome = asyncio.run(arena.play("direct", "gateway", START, [], 2, emit, lambda *_: pytest.fail("unexpected move"),
                                     model_settings=settings, prompt_variant=variant))
    assert outcome["reason"] == "resignation" and outcome["resigned_color"] == "white"
    assert [data["error"] for kind, _, data in events if kind == "attempt"] == ["format", None]
    assert all('{"move":"GG"}' in prompt for prompt in prompts)


def test_retry_resignation_charges_both_calls(monkeypatch):
    now, events = [0.0], []
    answers = iter(["bad", "GG"])

    async def request(*args, **kwargs):
        now[0] += .25
        return providers.ProviderResult(next(answers), 250, {"input_tokens": 3, "output_tokens": 2}, "a")

    async def emit(kind, ply, data):
        events.append((kind, ply, data))

    monkeypatch.setattr(arena, "monotonic", lambda: now[0])
    monkeypatch.setattr(providers, "request_move", request)
    outcome = asyncio.run(arena.play("a", "b", START, [], 2, emit, lambda *_: pytest.fail("unexpected move"),
                                     time_control={"initial_ms": 1000, "increment_ms": 0}))
    attempts = [data for kind, _, data in events if kind == "attempt"]
    assert outcome["reason"] == "resignation" and outcome["clock_ms"]["white"] == 500
    assert [a["usage"]["input_tokens"] for a in attempts] == [3, 3]
    assert attempts[-1]["resigned"] is True


def test_json_resignation_is_not_accepted_in_plain_mode(monkeypatch):
    outcome, events, _, _ = run_match(monkeypatch, ['{"move":"GG"}'])
    assert outcome["reason"] == "call_limit"
    assert events[-1][2]["error"] == "format"


@pytest.mark.parametrize("elapsed,reason,clock", [(.4, "resignation", 600), (1.0, "time_forfeit", 0)])
def test_resignation_charges_clock_and_flag_takes_precedence(monkeypatch, elapsed, reason, clock):
    now, events = [0.0], []

    async def request(*args, **kwargs):
        now[0] += elapsed
        return providers.ProviderResult("GG", round(elapsed * 1000), {"input_tokens": 3, "output_tokens": 2}, "a")

    async def emit(kind, ply, data):
        events.append((kind, ply, data))

    monkeypatch.setattr(arena, "monotonic", lambda: now[0])
    monkeypatch.setattr(providers, "request_move", request)
    outcome = asyncio.run(arena.play("a", "b", START, [], 1, emit, lambda *args: pytest.fail("unexpected move"),
                                     time_control={"initial_ms": 1000, "increment_ms": 0}))
    assert outcome["reason"] == reason and outcome["clock_ms"]["white"] == clock
    assert events[-1][2]["usage"]["input_tokens"] == 3
    assert bool(events[-1][2].get("resigned")) == (reason == "resignation")


def test_threefold_uses_opening_history(monkeypatch):
    history = ["g1f3", "g8f6", "f3g1", "f6g8"] * 2
    result, events, _, _ = run_match(monkeypatch, [], moves=history)
    assert result["result"] == "1/2-1/2"
    assert result["reason"] == "threefold_repetition"
    assert events == []


def test_reachable_threefold_is_the_movers_choice(monkeypatch):
    # Black could repeat for the third time with ...Ng8, but the game is not drawn until it is played.
    history = (["g1f3", "g8f6", "f3g1", "f6g8"] * 2)[:-1]
    result, _, _, prompts = run_match(monkeypatch, ["e7e5"], moves=history)
    assert result["reason"] == "call_limit"
    assert "Moves that draw immediately: f6g8\n" in prompts[0]
    result, _, _, prompts = run_match(monkeypatch, ["bad", "f6g8"], moves=history, cap=2)
    assert result["reason"] == "threefold_repetition"
    assert "Moves that draw immediately: f6g8\n" in prompts[1]


def test_fifty_move_draw_waits_for_the_move_and_yields_to_mate(monkeypatch):
    fen = "7k/8/6K1/8/8/8/8/R7 w - - 99 80"
    result, _, _, prompts = run_match(monkeypatch, ["a1a8"], fen=fen)
    assert result["reason"] == "checkmate" and result["result"] == "1-0"
    drawing = prompts[0].split("Moves that draw immediately: ")[1].split("\n")[0].split()
    assert "a1a8" not in drawing and "a1a7" in drawing
    result, _, _, _ = run_match(monkeypatch, ["a1a7"], fen=fen)
    assert result["reason"] == "fifty_moves"


def test_move_count_claim_draw(monkeypatch):
    result, _, _, _ = run_match(monkeypatch, [], fen="4k3/8/8/8/8/8/R7/4K3 w - - 100 51")
    assert result["reason"] == "fifty_moves"
    assert result["result"] == "1/2-1/2"


def test_retry_repeats_the_prompt_and_names_the_illegal_move_without_a_reason(monkeypatch):
    result, events, reviewed, prompts = run_match(monkeypatch, ["e2e5", "e2e4"], cap=2)
    assert result["status"] == "limit"
    assert f"[Situation]\n{START_PIECES}Recent moves: -\n" in prompts[0] and "FEN" not in prompts[0]
    assert not any(move.uci() in prompts[0] for move in chess.Board().legal_moves)
    assert prompts[1] == prompts[0] + (
        "\nYou answered e2e5, which is illegal in this position and was not played. Another invalid answer loses the game.")
    assert [data["error"] for kind, _, data in events if kind == "attempt"] == ["illegal", None]
    assert [data.get("illegal_move") for kind, _, data in events if kind == "attempt"] == ["e2e5", None]
    assert len(reviewed) == 1


def test_retry_after_a_format_error_does_not_repeat_the_answer(monkeypatch):
    _, events, _, prompts = run_match(monkeypatch, ["not a move", "e2e4"], cap=2)
    assert prompts[1] == prompts[0] + (
        "\nYour previous answer was not in the required format. Another invalid answer loses the game.")
    assert not any("illegal_move" in data for _, _, data in events)


TWO_KNIGHTS = "4k3/8/8/8/8/8/4N3/1N2K3 w - - 0 1"


@pytest.mark.parametrize("answer,error,field,fault", [
    ("Nc3", "format", "ambiguous_move", "which more than one of your pieces can play, so it was not played."),
    ("Ne5", "illegal", "illegal_move", "which is illegal in this position and was not played."),
    ("O-O", "illegal", "illegal_move", "which is illegal in this position and was not played."),
])
def test_san_retry_names_the_answer_and_what_went_wrong(monkeypatch, answer, error, field, fault):
    _, events, reviewed, prompts = run_match(
        monkeypatch, [json.dumps({"move": answer}), '{"move":"Nbc3","lines":[["Nbc3","Kd7"],["Nec3","Ke7"]]}'],
        fen=TWO_KNIGHTS, cap=2, variant="visual")
    assert prompts[1] == prompts[0] + f"\nYou answered {answer}, {fault} Another invalid answer loses the game."
    first, second = [data for kind, _, data in events if kind == "attempt"]
    assert (first["error"], first[field]) == (error, answer)
    assert second["analysis"] == {"lines": [["b1c3", "e8d7"], ["e2c3", "e8e7"]]}
    assert reviewed[0][2].uci() == "b1c3"


def test_san_names_only_the_pieces_that_can_move(monkeypatch):
    # The knight on e2 is pinned, so Nc3 can only mean the one on b1.
    _, _, reviewed, prompts = run_match(monkeypatch, ['{"move":"Nc3"}'], variant="visual",
                                        fen="k3r3/8/8/8/8/8/4N3/1N2K3 w - - 0 1")
    assert len(prompts) == 1 and reviewed[0][2].uci() == "b1c3"


def test_san_line_may_leave_out_the_check_sign(monkeypatch):
    _, events, _, _ = run_match(monkeypatch, ['{"move":"Rh8","lines":[["Rh8","Ke7"]]}'], variant="visual",
                                fen="4k3/8/8/8/8/8/8/4K2R w - - 0 1")
    attempt = next(data for kind, _, data in events if kind == "attempt")
    assert attempt["analysis"] == {"lines": [["h1h8", "e8e7"]]}


@pytest.mark.parametrize("cap", [2, 3, 200])
def test_second_explicit_invalid_answer_is_a_rule_loss(monkeypatch, cap):
    result, events, reviewed, _ = run_match(monkeypatch, ["not a move", "e2e5"], cap=cap)
    assert result == {"status": "completed", "result": "0-1", "reason": "invalid_move", "error": "illegal"}
    assert [data["error"] for kind, _, data in events if kind == "attempt"] == ["format", "illegal"]
    assert not reviewed


def test_summaries_are_published_but_never_reused_as_instructions(monkeypatch):
    prompts, published = [], []
    answers = iter(["bad", "e2e4", "e7e5"])

    async def request(model, prompt, summary, *, total_timeout):
        prompts.append(prompt)
        await summary("Public plan: play a2a3")
        return providers.ProviderResult(next(answers), 1, {"input_tokens": 150, "output_tokens": 20}, model)

    async def emit(kind, ply, data):
        if kind == "summary":
            published.append(data["text"])

    monkeypatch.setattr(providers, "request_move", request)
    asyncio.run(arena.play("a", "b", START, [], 3, emit, lambda *args: None))
    assert published == ["Public plan: play a2a3"] * 3
    assert all("Public plan" not in p for p in prompts)
    assert "Recent moves: White e2e4\n" in prompts[2] and "previous answer" not in prompts[2]


def test_recent_history_is_bounded_but_repetition_uses_complete_game(monkeypatch):
    moves = "e2e4 e7e5 g1f3 b8c6 f1b5 a7a6 b5a4 g8f6 e1g1 f8e7 f3e1 f6g8 e1f3 g8f6".split()
    # The last four half-moves return to the position after ...Be7.
    _, _, _, prompts = run_match(monkeypatch, ["d2d3"], moves=moves, variant="mixed")
    assert ("Recent moves: White Ba4, Black Nf6, White O-O, Black Be7, "
            "White Ne1, Black Ng8, White Nf3, Black Nf6\n") in prompts[0]
    assert "This position has occurred twice.\n" in prompts[0]
    assert "e2e4" not in prompts[0] and "Plan:" not in prompts[0]


@pytest.mark.parametrize("answer", ["e4", "`e2e4`", "  e2e4\n"])
def test_unambiguous_move_is_normalized_without_extra_call(monkeypatch, answer):
    _, events, reviewed, _ = run_match(monkeypatch, [answer])
    assert [data["uci"] for kind, _, data in events if kind == "move"] == ["e2e4"]
    assert len(reviewed) == 1


def test_forced_move_is_reviewed_without_consuming_a_call_or_crossing_position_boundary(monkeypatch):
    fen = "7k/7R/6K1/8/8/8/8/8 b - - 0 1"
    result, events, reviewed, prompts = run_match(monkeypatch, [], fen=fen, position_only=True)
    assert result["reason"] == "position_complete" and prompts == []
    assert [kind for kind, _, _ in events] == ["move"]
    assert events[0][2]["forced"] and reviewed[0][2].uci() == "h8g8"
    _, events, reviewed, prompts = run_match(monkeypatch, ["h7a7"], fen=fen, variant="mixed")
    assert [d["forced"] for k, _, d in events if k == "move"] == [True, False]
    assert len(prompts) == 1 and "Recent moves: Black Kg8\n" in prompts[0]
    assert len(reviewed) == 2


def test_token_reference_never_stops_a_retry_or_a_later_turn(monkeypatch):
    failed = providers.OutputBudgetExceeded({"usage": {"input_tokens": 30_001, "output_tokens": 60_001}}, "a", 10)
    answers = [failed, providers.ProviderResult("e4", 50, {"input_tokens": 200, "output_tokens": 9_000}, "a"),
               "e5", "Nf3"]
    result, events, reviewed, _ = run_match(monkeypatch, answers, white="same", black="same", cap=4)
    assert result["reason"] == "call_limit"
    assert [move.uci() for _, _, move in reviewed] == ["e2e4", "e7e5", "g1f3"]
    attempts = [data for kind, _, data in events if kind == "attempt"]
    assert [a["error"] for a in attempts] == ["provider_output_limit", None, None, None]
    assert attempts[0]["usage"]["input_tokens"] == 30_001
    assert attempts[1]["usage"]["output_tokens"] == 9_000


def test_missing_usage_keeps_valid_move_without_fabricating_cost(monkeypatch):
    answer = providers.ProviderResult("e2e4", 5, {"input_tokens": 42}, "test")
    result, events, reviewed, _ = run_match(monkeypatch, [answer, "e7e5"], cap=2)
    assert result["reason"] == "call_limit"
    assert [move.uci() for _, _, move in reviewed] == ["e2e4", "e7e5"]
    assert next(d for k, _, d in events if k == "attempt")["usage"] == {"input_tokens": 42}


def test_quota_wait_is_outside_clock_and_quota_failure_never_starts_turn(monkeypatch):
    now, events = [0.0], []

    async def wait(*args):
        now[0] += 10
        if events:
            raise providers.ProviderInterrupted("provider_quota")

    async def request(*args, **kwargs):
        now[0] += .25
        return providers.ProviderResult("e4", 250, {"input_tokens": 222, "output_tokens": 20}, "test")

    async def emit(kind, ply, data):
        events.append(kind)

    monkeypatch.setattr(arena, "monotonic", lambda: now[0])
    monkeypatch.setattr(providers, "wait_for_capacity", wait)
    monkeypatch.setattr(providers, "request_move", request)
    result = asyncio.run(arena.play("a", "b", START, [], 2, emit, lambda *args: None,
                                   time_control={"initial_ms": 1000, "increment_ms": 0}))
    assert result["reason"] == "provider_quota" and result["clock_ms"] == {"white": 750, "black": 1000}
    assert events == ["turn", "attempt", "move"]


@pytest.mark.parametrize("answer", [
    "e2e4 e4", "e2e4\nExplanation: center", "e2e4\nPlan:",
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


@pytest.mark.parametrize("details", [
    {"type": "refusal", "category": "cyber", "explanation": "Declined."},
    {"type": "refusal", "category": "reasoning_extraction", "explanation": "Declined."},
    {"type": "refusal", "category": None, "explanation": None},
    None,
])
def test_refusal_records_details_without_retry_or_move(monkeypatch, details):
    failure = providers.ProviderInterrupted("provider_refusal", stop_details=details)
    result, events, reviewed, prompts = run_match(monkeypatch, [failure], cap=2)
    attempts = [data for kind, _, data in events if kind == "attempt"]
    assert len(prompts) == len(attempts) == 1
    assert not reviewed and not any(kind == "move" for kind, _, _ in events)
    assert result["status"] == "interrupted" and result["reason"] == "provider_refusal"
    if details is None:
        assert "stop_details" not in attempts[0] and "stop_details" not in result
    else:
        assert attempts[0]["stop_details"] == result["stop_details"] == details


@pytest.mark.parametrize("timed", [False, True])
def test_book_moves_finish_before_first_paid_turn(monkeypatch, timed):
    events, calls, reviews = [], [], []
    moves = ["e2e4", "c7c5", "g1f3", "d7d6", "d2d4", "c5d4", "f3d4", "g8f6", "b1c3"]
    clock = {"initial_ms": 1_800_000, "increment_ms": 0} if timed else None

    async def emit(kind, ply, data):
        events.append((kind, ply, data))

    async def request(model, prompt, summary, *, total_timeout):
        calls.append((model, prompt, len(events)))
        return providers.ProviderResult("a7a6", 1, {}, model)

    monkeypatch.setattr(arena, "OPENING_MOVE_SECONDS", 0)
    monkeypatch.setattr(providers, "request_move", request)
    result = asyncio.run(arena.play("a", "b", START, moves, 1, emit, lambda *args: reviews.append(args),
                                    auto_opening=True, time_control=clock))
    board = chess.Board()
    for i, uci in enumerate(moves):
        san = board.san(chess.Move.from_uci(uci))
        board.push_uci(uci)
        assert events[i] == ("opening_move", i + 1, {"uci": uci, "san": san, "fen": board.fen()})
    assert events[len(moves)][:2] == ("turn", 1)
    assert events[len(moves)][2].get("clock_ms") == ({"white": 1_800_000, "black": 1_800_000} if timed else None)
    assert len(calls) == 1 and calls[0][0] == "b" and calls[0][2] == len(moves) + 1
    assert "Nc3, Nd4" in calls[0][1] and "Black c7c5, White g1f3" in calls[0][1]
    assert len(reviews) == 1 and reviews[0][0] == 1 and reviews[0][1].fen() == board.fen()
    assert result["reason"] == "call_limit"


def test_cap_stops_before_retry(monkeypatch):
    result, events, _, _ = run_match(monkeypatch, ["e2e5"], cap=1)
    assert result["status"] == "limit"
    assert len([event for event in events if event[0] == "turn"]) == 1


@pytest.mark.parametrize("variant", ["baseline", "uci", "mixed", "san", "visual"])
def test_same_position_same_prompt_across_models(monkeypatch, variant):
    _, _, _, first = run_match(monkeypatch, ["e7e5"], moves=["e2e4"], variant=variant)
    _, _, _, second = run_match(monkeypatch, ["e7e5"], moves=["e2e4"], black="another-provider", variant=variant)
    assert first == second and len(first) == 1


@pytest.mark.parametrize("variant", ["baseline", "uci", "mixed", "san", "visual"])
def test_prompt_variants_leave_finding_legal_moves_to_the_model(monkeypatch, variant):
    opening = ["f2f3", "e7e5", "g2g4"]
    result, events, _, prompts = run_match(monkeypatch, ["Qh9", "Qh4#"], moves=opening,
                                            cap=2, position_only=True, variant=variant)
    assert result["reason"] == "checkmate"
    assert [d["uci"] for k, _, d in events if k == "move"] == ["d8h4"]
    history = "White f3, Black e5, White g4" if variant in ("mixed", "san", "visual") else "White f2f3, Black e7e5, White g2g4"
    assert f"Recent moves: {history}\n" in prompts[0]
    assert len(prompts) == 2
    for prompt in prompts:
        assert not any(text in prompt for text in ("Legal moves", "d8h4", "Qh4", "Qh9"))
    assert prompts[1].endswith("\nYour previous answer was not in the required format. Another invalid answer loses the game.")


@pytest.mark.parametrize("native", ["gpt-6.1-terra", "claude-sonnet-5-5", "gemini-3.8-flash", "kimi-k3", "future-model"])
@pytest.mark.parametrize("variant", ["baseline", "uci", "mixed", "san", "visual"])
def test_gateway_requests_public_analysis_on_both_sides_without_changing_notation(monkeypatch, native, variant):
    calls, events = [], []
    san = variant in ("san", "visual")
    answers = [["e4", "e5"], ["e5", "Nf3"]] if san else [["e2e4", "e7e5"], ["e7e5", "g1f3"]]
    settings = {
        "white": {"id": "direct", "provider": "openai", "api_model_id": "gpt-6-luna", "reasoning_effort": "medium"},
        "black": {"id": "gateway", "provider": "baze", "api_model_id": native, "reasoning_effort": "medium"},
    }

    async def request(model, prompt, summary, *, configuration, total_timeout):
        line = answers[len(calls)]
        calls.append(model)
        assert '"comment"' in prompt and '"lines"' in prompt and "only the UCI move" not in prompt
        if model == "direct":
            await summary("Public summary")
        answer = json.dumps({"move": line[0], "lines": [line], "comment": "Central control"})
        return providers.ProviderResult(answer, 1, {}, model)

    async def emit(kind, ply, data):
        events.append((kind, data))

    monkeypatch.setattr(providers, "request_move", request)
    asyncio.run(arena.play("direct", "gateway", START, [], 2, emit, lambda *_: None,
                           model_settings=settings, prompt_variant=variant))
    assert calls == ["direct", "gateway"]
    assert [e["uci"] for k, e in events if k == "move"] == ["e2e4", "e7e5"]
    assert [e["analysis"] for k, e in events if k == "attempt"] == [
        {"lines": [["e2e4", "e7e5"]], "comment": "Central control"},
        {"lines": [["e7e5", "g1f3"]], "comment": "Central control"}]
    assert [e["text"] for k, e in events if k == "summary"] == ["Public summary"]


def test_visual_publishes_only_valid_public_extras(monkeypatch):
    answer = json.dumps({"move": "e2e4", "lines": [
        ["e2e4", "e7e5", "g1f3"], ["d2d4", "d7d5"], ["e2e4", "e7e5", "g1f3"],
        ["g1f3"]], "comment": "Central control"})
    _, events, reviewed, prompts = run_match(monkeypatch, [answer], variant="visual")
    attempt = next(data for kind, _, data in events if kind == "attempt")
    assert attempt["analysis"] == {"lines": [["e2e4", "e7e5", "g1f3"], ["d2d4", "d7d5"]],
                                   "comment": "Central control", "rejected": 2}
    assert len(reviewed) == 1 and reviewed[0][2].uci() == "e2e4"
    assert not any(kind == "summary" for kind, _, _ in events)
    assert '"move"' in prompts[0] and '"lines"' in prompts[0] and "chess annotation" in prompts[0]


@pytest.mark.parametrize("extra", [
    {"lines": [["e2e4", "e7e5", "e2e5"]]},
    {"lines": [["e2e2"]]},
    {"lines": [["e2e4"] * 7]},
    {"lines": [["e5"]]},
    {"lines": "e2e4"},
    {"comment": "<think>secret</think>"},
    {"comment": "<|analysis|>secret"},
    {"comment": "private\\nidea"},
    {"comment": "first\nsecond"},
    {"comment": "x" * 241},
    {"comment": 12},
])
def test_visual_bad_extras_never_retry_or_replace_move(monkeypatch, extra):
    _, events, reviewed, _ = run_match(monkeypatch, [json.dumps({"move": "e2e4", **extra})],
                                        cap=2, position_only=True, variant="visual")
    attempts = [data for kind, _, data in events if kind == "attempt"]
    assert len(attempts) == 1 and attempts[0]["error"] is None
    assert attempts[0]["analysis"] == {"lines": [], "rejected": 1}
    assert reviewed[0][2].uci() == "e2e4"


@pytest.mark.parametrize("answer", ['{"move":"e2e4"}', '```json\n{"move":"e2e4"}\n```', "e2e4", "e4"])
def test_visual_without_extras(monkeypatch, answer):
    _, events, reviewed, _ = run_match(monkeypatch, [answer], variant="visual")
    attempt = next(data for kind, _, data in events if kind == "attempt")
    assert "analysis" not in attempt
    assert reviewed[0][2].uci() == "e2e4"


@pytest.mark.parametrize("answer", [
    '{"move":"e2e4","move":"d2d4"}', '{"move":"e2e4","lines":',
    '{"move":"e2e5"}', '{"move":"e2e4"} extra', "Play e2e4", "e2e4 d2d4", "`e2e4`",
    '{"move":"e2e4","comment":"a","comment":"b"}',
])
def test_visual_invalid_answer_retries_without_leaking_extras(monkeypatch, answer):
    _, events, reviewed, prompts = run_match(monkeypatch, [answer, '{"move":"d2d4"}'],
                                              cap=2, variant="visual")
    attempts = [data for kind, _, data in events if kind == "attempt"]
    assert attempts[0]["error"] in ("format", "illegal") and "analysis" not in attempts[0]
    assert attempts[1]["error"] is None and reviewed[0][2].uci() == "d2d4"
    assert '"lines"' in prompts[1] and answer not in prompts[1]


def test_visual_terminal_position_does_not_request_move(monkeypatch):
    result, events, _, _ = run_match(monkeypatch, [], fen="7k/6Q1/6K1/8/8/8/8/8 b - - 0 1",
                                      variant="visual")
    assert result["reason"] == "checkmate" and not events


def test_visual_line_cannot_continue_after_mate(monkeypatch):
    answer = json.dumps({"move": "d8h4", "lines": [["d8h4", "e1e2"]]})
    _, events, reviewed, _ = run_match(monkeypatch, [answer], moves=["f2f3", "e7e5", "g2g4"],
                                        variant="visual")
    attempt = next(data for kind, _, data in events if kind == "attempt")
    assert attempt["analysis"] == {"lines": [], "rejected": 1}
    assert reviewed[0][2].uci() == "d8h4"


def test_strength_has_no_total_deadline_and_reports_wait_and_retries(monkeypatch):
    now, records = [0.0], []
    replies = iter([("bad", 3), ("e4", 900)])

    async def wait(*args):
        now[0] += 2

    async def request(model, prompt, summary, *, total_timeout):
        assert total_timeout is None and "Seconds" not in prompt
        answer, seconds = next(replies)
        now[0] += seconds
        return providers.ProviderResult(answer, seconds * 1000, {}, model)

    async def emit(kind, ply, data):
        records.append((kind, data))

    monkeypatch.setattr(arena, "monotonic", lambda: now[0])
    monkeypatch.setattr(providers, "wait_for_capacity", wait)
    monkeypatch.setattr(providers, "request_move", request)
    outcome = asyncio.run(arena.play("a", "b", START, [], 2, emit, lambda *args: None, position_only=True))
    assert outcome == {"status": "limit", "reason": "position_complete", "result": "*"}
    assert all("clock_ms" not in d for _, d in records)
    assert [d["queue_ms"] for k, d in records if k == "attempt"] == [2000, 2000]
    move = next(d for k, d in records if k == "move")
    assert (move["uci"], move["move_ms"], move["provider_ms"]) == ("e2e4", 907000, 903000)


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
    monkeypatch.setattr(openai.httpx, "AsyncClient", lambda **kwargs: original(transport=httpx.MockTransport(handler), **kwargs))
    summaries = []

    async def collect(text):
        summaries.append(text)

    result = asyncio.run(providers.request_move("gpt-6.1-terra", "prompt", collect))
    assert result.text == "e2e4" and result.version == "versioned-model"
    assert result.usage["reasoning_tokens"] == 2 and summaries == []
    assert request_data["reasoning"] == {"effort": "medium", "summary": "concise"}
    assert "max_output_tokens" not in request_data
    assert request_data["service_tier"] == "default" and "tools" not in request_data
    assert request_data["store"] is False
    assert "estimated_cost_usd" not in result.usage


def test_provider_missing_completed_is_interrupted(monkeypatch):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    original = httpx.AsyncClient
    transport = httpx.MockTransport(lambda request: httpx.Response(200, text='data: {"type":"response.created"}\n\n'))
    monkeypatch.setattr(openai.httpx, "AsyncClient", lambda **kwargs: original(transport=transport, **kwargs))

    async def collect(text):
        raise AssertionError(text)

    with pytest.raises(providers.ProviderInterrupted):
        asyncio.run(providers.request_move("gpt-6.1-terra", "prompt", collect))


def provider_response(monkeypatch, response):
    monkeypatch.setenv("OPENAI_API_KEY", "test-key")
    original = httpx.AsyncClient
    transport = httpx.MockTransport(lambda request: response)
    monkeypatch.setattr(openai.httpx, "AsyncClient", lambda **kwargs: original(transport=transport, **kwargs))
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
    usage = openai._usage(completed, "gpt-6.1-terra")
    assert usage["estimated_cost_usd"] == pytest.approx((600 + 400 * 0.05 + 200 * 5) / 1_000_000)
    assert openai._usage(completed, "gpt-6.2-sol")["estimated_cost_usd"] == pytest.approx(
        (600 * 2 + 400 * 0.10 + 200 * 10) / 1_000_000)
    assert "estimated_cost_usd" not in openai._usage({"usage": {"input_tokens": 100}}, "gpt-6.1-terra")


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
    (100, ["limit", "limit"], "forfeit"),
    (100, ["limit", "d8h4"], "completed"),
    (100, ["e2e5", "limit"], "forfeit"),
])
def test_truncation_retries_same_position_within_call_budget(monkeypatch, cap, answers, status):
    requests, moves, records = [], [], []
    replies = iter(answers)
    async def send(model, prompt, summary, *, total_timeout):
        requests.append(prompt)
        reply = next(replies)
        if reply == "limit":
            await summary("Black has a mate on h4.")
            raise providers.OutputBudgetExceeded({"usage": {"input_tokens": 150, "output_tokens": 24_000}}, model, 200)
        return providers.ProviderResult(reply, 4, {"input_tokens": 150, "output_tokens": 20}, model)
    async def emit(kind, ply, data):
        if kind == "attempt":
            records.append(data)
    monkeypatch.setattr(providers, "request_move", send)
    outcome = asyncio.run(arena.play("terra", "luna", START, ["f2f3", "e7e5", "g2g4"], cap,
                                     emit, lambda ply, board, move: moves.append(move.uci())))
    assert outcome["status"] == ("completed" if status == "forfeit" else status) and len(requests) == len(answers)
    for i, answer in enumerate(answers):
        if answer == "limit":
            assert records[i]["error"] == "provider_output_limit"
            assert records[i]["usage"]["output_tokens"] == 24_000
            if i + 1 < len(answers):
                previous, retry = requests[i], requests[i + 1]
                assert previous.splitlines()[1] == retry.splitlines()[1]
                assert "Black has a mate" not in retry
                assert retry == previous + "\nYour previous answer was cut off before it was complete."
    assert moves == (["d8h4"] if status == "completed" else [])
    assert outcome["result"] == {"completed": "0-1", "forfeit": "1-0"}.get(status, "*")
    assert (outcome["reason"] == "invalid_move") == (status == "forfeit")


def test_timed_opening_retries_and_both_clocks(monkeypatch):
    now = [0.0]
    events, prompts = [], []
    replies = iter([("e7e4", 1.0), ("e7e5", 2.0), ("e2e4", 3.0)])

    async def request(model, prompt, summary, *, total_timeout):
        assert total_timeout is None
        prompts.append(prompt)
        answer, elapsed = next(replies)
        now[0] += elapsed
        return providers.ProviderResult(answer, 0, {"input_tokens": 90, "output_tokens": 45}, model)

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
    assert "Time left: you 900s, opponent 897s\n" in prompts[2]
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
        return providers.ProviderResult("e2e4", 500, {"input_tokens": 90, "output_tokens": 45}, model)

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


def test_timed_output_recovery_shares_clock_and_checkmate_takes_priority(monkeypatch):
    now, events, prompts = [0.0], [], []

    async def request(model, prompt, summary, *, total_timeout):
        prompts.append(prompt)
        now[0] += .25
        if len(prompts) == 1:
            raise providers.OutputBudgetExceeded({"usage": {"input_tokens": 120, "output_tokens": 32_768}}, model, 250)
        return providers.ProviderResult("d8h4", 250, {"input_tokens": 110, "output_tokens": 30}, model)

    async def emit(kind, ply, data):
        events.append((kind, data))

    monkeypatch.setattr(arena, "monotonic", lambda: now[0])
    monkeypatch.setattr(providers, "request_move", request)
    outcome = asyncio.run(arena.play("w", "b", START, ["f2f3", "e7e5", "g2g4"], 2, emit,
                                    lambda *args: None,
                                    time_control={"initial_ms": 1000, "increment_ms": 0}))
    assert "Time left: you 1s, opponent 1s\n" in prompts[0]
    assert outcome == {"status": "completed", "result": "0-1", "reason": "checkmate",
                       "clock_ms": {"white": 1000, "black": 500}}
    assert [data["clock_ms"]["black"] for kind, data in events if kind == "attempt"] == [750, 500]


def test_prompt_gives_the_situation_rules_and_answer_without_a_role_or_advice(monkeypatch):
    now, prompts = [0.0], []
    replies = iter([("e2e4", 12.4), ("e7e5", 3.0), ("g1f3", 1.0)])

    async def request(model, prompt, summary, *, total_timeout):
        prompts.append(prompt)
        answer, elapsed = next(replies)
        now[0] += elapsed
        return providers.ProviderResult(answer, 0, {}, model)

    async def emit(*_):
        pass

    monkeypatch.setattr(arena, "monotonic", lambda: now[0])
    monkeypatch.setattr(providers, "request_move", request)
    asyncio.run(arena.play("w", "b", START, [], 3, emit, lambda *args: None, prompt_variant="visual",
                           time_control={"initial_ms": 1800000, "increment_ms": 0}))
    assert "last move" not in prompts[0] and "last move" not in prompts[1]
    assert prompts[2] == f"""[Situation]
White pieces: Ke1, Qd1, Ra1, Rh1, Bc1, Bf1, Nb1, Ng1, pawns a2 b2 c2 d2 f2 g2 h2 e4
Black pieces: Ke8, Qd8, Ra8, Rh8, Bc8, Bf8, Nb8, Ng8, pawns e5 a7 b7 c7 d7 f7 g7 h7
To move: White
Castling rights: White O-O and O-O-O, Black O-O and O-O-O
Half-moves since the last capture or pawn move: 0
Recent moves: White e4, Black e5
Time left: you 1787s, opponent 1797s
Time spent on your last move: 12s

[Rules]
- Standard chess rules apply. Illegal moves cannot be played.
- Moves are written in standard algebraic notation (SAN). If two pieces of the same kind can reach the square, say which, as in Nbd2 or R1e2.
- The clock of the side to move runs while it thinks. No time is added.
- A side whose clock reaches 0 loses, even in a winning position. It is a draw if the opponent lacks mating material.
- Threefold repetition and the 50-move rule are automatic draws.
- Resignation is allowed.

[Answer]
Return only JSON:
{{"move":"SAN","lines":[["SAN","SAN"]],"comment":"brief chess annotation"}}
- move: the move you play.
- lines: optional. Short pairs of a legal move and a legal opponent reply, one for your choice and one alternative. Omit uncertain lines.
- comment: optional. A position comment for spectators.
To resign: {{"move":"GG"}}"""


@pytest.mark.parametrize("fen,expected", [
    ("4k3/8/8/3pP3/8/8/8/4K2R w K d6 0 2", ["White pieces: Ke1, Rh1, pawns e5", "Black pieces: Ke8, pawns d5", "To move: White",
                                            "Castling rights: White O-O, Black none", "En passant square: d6"]),
    ("4k3/8/8/8/8/8/8/R3K3 b - - 7 40", ["White pieces: Ke1, Ra1\nBlack pieces: Ke8\nTo move: Black\nCastling rights: White none, Black none\n"
                                        "Half-moves since the last capture or pawn move: 7\n"]),
])
def test_pieces_say_everything_the_fen_said(fen, expected):
    board = chess.Board(fen)
    text = "\n".join(arena._pieces(board)) + "\n"
    assert all(line in text for line in expected)
    assert ("En passant" in text) == board.has_legal_en_passant()


def test_untimed_positions_mention_no_clock_or_resignation(monkeypatch):
    _, _, _, prompts = run_match(monkeypatch, ["e2e4"], position_only=True)
    assert not re.search("clock|time|resign", prompts[0], re.IGNORECASE)
