"""Neutral model-vs-model chess match execution."""

import asyncio
import json
import re
import unicodedata
from collections import deque
from time import monotonic
from typing import Literal

import chess

from . import providers
from .provider_adapters.common import capture_timing
from .provider_policy import RuntimeModel


Benchmark = Literal["timed", "strength"]
PromptVariant = Literal["baseline", "uci", "mixed", "san", "visual"]
MAX_CALLS = 200
OPENING_MOVE_SECONDS = 0.65
PROMPT_VERSION = "arena-adaptive-v14"
DEFAULT_VARIANT: PromptVariant = "baseline"
MATCH_SETTINGS = {
    "prompt_version": PROMPT_VERSION,
    "prompt_variant": DEFAULT_VARIANT,
    "benchmark": "timed",
    "max_calls": MAX_CALLS,
    "http_inactivity_timeout_seconds": providers.REQUEST_TIMEOUT_SECONDS,
    "token_reference": {"input_tokens": 30_000, "output_tokens": 60_000},
    "max_attempts_per_ply": 2,
    "time_control": {"initial_ms": 30 * 60_000, "increment_ms": 0},
}


def public_analysis_requested(variant: PromptVariant, model_settings: dict[str, RuntimeModel] | None) -> bool:
    # A different answer format for one side would skew both time and token comparisons.
    return variant == "visual" or bool(model_settings and any(
        m["provider"] in ("baze", "anthropic") for m in model_settings.values()
    ))


def _prompt(board, color, choices, clock, history, variant, *, public_analysis, retry=False, allow_resignation=True):
    notation = "SAN" if variant == "san" else "UCI"
    if public_analysis:
        scope = "Prefer short pairs, one for your choice and one alternative." if variant == "visual" else "Prefer one short pair."
        answer = (
            f'Return only JSON: {{"move":"{notation}","lines":[["{notation}","{notation}"]],"comment":"brief chess annotation"}}. '
            f'For spectators, optionally include a position comment and legal variations in {notation}: '
            f'a listed move followed by a legal opponent reply. {scope} Omit uncertain lines.'
        )
    else:
        answer = f"Return only its {notation} notation." if retry else f"Reply with only the {notation} move."
    if allow_resignation:
        answer += (" If you judge your winning chances negligible, you may resign even without forced mate. "
                   "Play for a draw if realistic. To resign return " + ('{"move":"GG"}.' if public_analysis else "GG."))
    if retry:
        return (f"Chess retry as {color}. Choose one legal move. {answer}\n"
                f"FEN: {board.fen()}\nLegal: {choices}")
    if variant == "baseline":
        instructions = (f"Play chess as {color}. Choose the strongest listed move. All moves are legal. "
                        f"Check threats briefly. {answer}")
    else:
        instructions = (
            f"Play chess as {color}. Choose the strongest listed move. Trust the supplied position and legal moves. "
            "Use familiar patterns for routine decisions. Focus on immediate threats and tactics; "
            "calculate deeper when needed. Avoid revisiting settled lines. Once confident, play your move. "
            + answer
        )
    # A third occurrence would have ended the game before reaching this point.
    occurrences = 2 if board.is_repetition(2) else 1
    context = f"Occurrences: {occurrences}."
    if clock is not None:
        opponent = "black" if color == "white" else "white"
        context += f" Seconds (you/opp): {clock[color] // 1000}/{clock[opponent] // 1000}"
    return (f"{instructions}\nFEN: {board.fen()}\nLast 8 ply: {' '.join(history) or '-'}\n"
            f"{context}\nLegal: {choices}")


_UCI = re.compile(r"[a-h][1-8][a-h][1-8][qrbn]?")


def _parse_move(board, answer):
    # Never extract a move from analysis, a list, or an ambiguous SAN answer.
    text = answer.strip()
    if text.startswith("`") and text.endswith("`"):
        text = text[1:-1]
    try:
        if _UCI.fullmatch(text):
            move = chess.Move.from_uci(text)
            if move not in board.legal_moves:
                return None, "illegal"
        else:
            move = board.parse_san(text)
    except ValueError:
        return None, "format"
    return (move, None) if move else (None, "illegal")


_PRIVATE_MARKER = re.compile(
    r"<\s*/?\s*(?:think|thinking|analysis|reasoning|scratchpad|private|reflection)\b"
    r"|\[\s*/?\s*(?:think|thinking|analysis|reasoning|scratchpad|private|reflection)\s*\]"
    r"|<\|[^>]*\|>|chain[\s-]*of[\s-]*thought",
    re.IGNORECASE,
)


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


_RESIGN = object()


def _parse_answer(board, answer, *, structured, san_lines, allow_resignation):
    text = answer.strip()
    if allow_resignation and text == "GG":
        return _RESIGN, None, None
    if not structured:
        move, error = _parse_move(board, text)
        return move, error, None
    fenced = re.fullmatch(r"```(?:json)?\s*(\{.*\})\s*```", text, re.IGNORECASE | re.DOTALL)
    if fenced:
        text = fenced[1]
    if not text.startswith("{"):
        # Unlike the legacy format, the visual fallback is a plain single move.
        if "`" in text:
            return None, "format", None
        move, error = _parse_move(board, text)
        return move, error, None
    try:
        obj = json.loads(text, object_pairs_hook=_unique_object,
                         parse_int=lambda _: None, parse_float=lambda _: None,
                         parse_constant=lambda _: None)
    except (ValueError, RecursionError):
        return None, "format", None
    if not isinstance(obj, dict) or not isinstance(obj.get("move"), str):
        return None, "format", None
    if allow_resignation and not fenced and obj["move"] == "GG":
        return _RESIGN, None, None
    move, error = _parse_move(board, obj["move"])
    if error:
        return None, error, None

    lines = []
    rejected = 0
    if "lines" in obj:
        branches = obj["lines"]
        if not isinstance(branches, list):
            rejected += 1
        else:
            rejected += max(0, len(branches) - 3)
            seen = set()
            for branch in branches[:3]:
                if not isinstance(branch, list) or not 1 <= len(branch) <= 6:
                    rejected += 1
                    continue
                position = board.copy()
                normalized = []
                for token in branch:
                    if not isinstance(token, str) or (not san_lines and not _UCI.fullmatch(token)):
                        break
                    candidate, error = _parse_move(position, token)
                    if error or (normalized and _outcome(position)):
                        break
                    if san_lines and position.san(candidate) != token:
                        break
                    normalized.append(candidate.uci())
                    position.push(candidate)
                if len(normalized) != len(branch) or tuple(normalized) in seen:
                    rejected += 1
                    continue
                seen.add(tuple(normalized))
                lines.append(normalized)

    comment = obj.get("comment")
    if "comment" in obj:
        if (not isinstance(comment, str) or not comment.strip() or len(comment) > 240
                or any(unicodedata.category(char).startswith("C") for char in comment)
                or re.search(r"\\[nrt]", comment)
                or _PRIVATE_MARKER.search(comment)):
            rejected += 1
            comment = None
        else:
            comment = comment.strip()
    analysis = {"lines": lines}
    if comment:
        analysis["comment"] = comment
    if rejected:
        analysis["rejected"] = min(rejected, 1000)
    return move, None, analysis if lines or comment or rejected else None


def _outcome(board: chess.Board):
    if board.is_checkmate():
        return {"status": "completed", "result": "0-1" if board.turn == chess.WHITE else "1-0",
                "reason": "checkmate"}
    for reason, check in (
        ("stalemate", board.is_stalemate),
        ("insufficient_material", board.is_insufficient_material),
        ("seventyfive_moves", board.is_seventyfive_moves),
        ("fivefold_repetition", board.is_fivefold_repetition),
        ("fifty_moves", board.can_claim_fifty_moves),
        ("threefold_repetition", board.can_claim_threefold_repetition),
    ):
        if check():
            return {"status": "completed", "result": "1/2-1/2", "reason": reason}
    return None


async def _request(model, prompt, options, emit, ply, seconds):
    """Charge provider time only, including on truncation, timeout and invalid answers."""
    buffered = []
    last_flush = excluded = 0.0
    timer = None

    async def flush():
        nonlocal last_flush, excluded
        if not buffered:
            return
        if timer is not None and seconds is not None:
            timer.reschedule(None)
        paused = monotonic()
        try:
            await emit("summary", ply, {"text": "".join(buffered)})
        finally:
            excluded += monotonic() - paused
            if timer is not None and seconds is not None:
                left = seconds - (monotonic() - started - excluded)
                timer.reschedule(asyncio.get_running_loop().time() + max(0, left))
        buffered.clear()
        last_flush = monotonic()

    async def summary(text):
        buffered.append(text)
        if monotonic() - last_flush >= .12:
            await flush()

    started = monotonic()
    response = error = stop_details = None
    try:
        async with asyncio.timeout(seconds) as timer:
            response = await providers.request_move(model, prompt, summary, **options)
    except TimeoutError:
        error = "time_forfeit" if timer.expired() else "provider_timeout"
    except providers.OutputBudgetExceeded as exc:
        response, error = exc, "provider_output_limit"
    except providers.ProviderInterrupted as exc:
        error = str(exc)
        stop_details = exc.stop_details
    finally:
        timer = None
        elapsed = monotonic() - started - excluded
        await flush()
    return response, error, elapsed, stop_details


async def play(
    white, black, start_fen, moves, max_calls, emit, on_move, *,
    time_control=None, model_settings: dict[str, RuntimeModel] | None = None,
    position_only=False, prompt_variant: PromptVariant = DEFAULT_VARIANT, auto_opening=False,
    copy_before=True,
) -> dict:
    """Play from a starting position and its complete UCI history."""
    if not 1 <= max_calls <= MAX_CALLS:
        raise ValueError("max_calls out of range")
    board = chess.Board(start_fen) if start_fen else chess.Board()
    public_analysis = public_analysis_requested(prompt_variant, model_settings)
    use_san_history = prompt_variant in ("mixed", "san")
    history = deque(maxlen=8)
    for index, uci in enumerate(moves):
        move = chess.Move.from_uci(uci)
        if move not in board.legal_moves:
            raise ValueError("illegal opening move")
        san = board.san(move) if auto_opening or use_san_history else None
        if index >= len(moves) - history.maxlen:
            history.append(san if use_san_history else uci)
        board.push(move)
        if auto_opening:
            # Book plies have their own sequence, outside model clocks, budgets and review.
            await asyncio.sleep(OPENING_MOVE_SECONDS)
            await emit("opening_move", index + 1, {"uci": uci, "san": san, "fen": board.fen()})
    if auto_opening:
        await asyncio.sleep(OPENING_MOVE_SECONDS)

    calls = ply = 0
    remaining = ({"white": float(time_control["initial_ms"]), "black": float(time_control["initial_ms"])}
                 if time_control is not None else None)

    def clocks():
        return {color: max(0, round(value)) for color, value in remaining.items()}

    def finish(result):
        if remaining is not None:
            result["clock_ms"] = clocks()
        return result

    def flag(color):
        draw = board.has_insufficient_material(not board.turn)
        return finish({"status": "completed", "result": "1/2-1/2" if draw else
                       ("0-1" if color == "white" else "1-0"),
                       "reason": "time_insufficient_material" if draw else "time_forfeit",
                       "flagged_color": color})

    while True:
        outcome = _outcome(board)
        if outcome:
            return finish(outcome)
        if position_only and ply:
            return finish({"status": "limit", "result": "*", "reason": "position_complete"})
        if calls >= max_calls:
            return finish({"status": "limit", "result": "*", "reason": "call_limit"})
        ply += 1
        move_started = monotonic()
        provider_seconds = 0.0
        color = "white" if board.turn == chess.WHITE else "black"
        model = white if board.turn == chess.WHITE else black
        # Preserve identical candidate order across notations, without ranking moves.
        legal = sorted(board.legal_moves, key=chess.Move.uci)
        forced = len(legal) == 1
        move = legal[0] if forced else None
        if not forced:
            describe = board.san if prompt_variant == "san" else chess.Move.uci
            choices = " ".join(map(describe, legal))
            configuration = model_settings[color] if model_settings is not None else None
            # The match clock is the only total deadline. HTTP inactivity still applies.
            options = {"total_timeout": None}
            if configuration is not None:
                options["configuration"] = configuration
            attempt = 0
            truncated = False

        while move is None:
            if calls >= max_calls:
                return finish({"status": "limit", "result": "*", "reason": "call_limit"})
            if remaining is not None and remaining[color] <= 0:
                return flag(color)
            attempt += 1
            clock = clocks() if remaining is not None else None
            prompt = _prompt(board, color, choices, clock, history, prompt_variant,
                             public_analysis=public_analysis, retry=attempt > 1,
                             allow_resignation=not position_only)
            queued = monotonic()
            try:
                # Estimate the ASCII prompt and chat framing only for provider rate limits.
                await providers.wait_for_capacity(configuration, len(prompt) + 64)
            except providers.ProviderInterrupted as exc:
                return finish({"status": "interrupted", "result": "*", "reason": str(exc),
                               "queue_ms": round((monotonic() - queued) * 1000)})

            try:
                record = {"model": model, "color": color, "attempt": attempt,
                          "queue_ms": round((monotonic() - queued) * 1000)}
                if configuration is not None:
                    record["summary_requested"] = providers.requests_public_summary(configuration)
                turn = record.copy()
                if clock is not None:
                    turn["clock_ms"] = clock
                await emit("turn", ply, turn)
                calls += 1
                seconds = remaining[color] / 1000 if remaining is not None else None
                with capture_timing() as timing:
                    response, error, elapsed, stop_details = await _request(model, prompt, options, emit, ply, seconds)
            finally:
                # Cancellation can arrive while publishing the turn, before dispatch.
                providers.release_capacity()
            provider_seconds += elapsed
            record.update(timing)
            if response is not None:
                record.update(latency_ms=response.latency_ms, usage=response.usage, version=response.version)
            else:
                record["latency_ms"] = round(elapsed * 1000)
            if remaining is not None:
                remaining[color] = max(0, remaining[color] - elapsed * 1000)
                if remaining[color] <= 0 or error == "time_forfeit":
                    remaining[color] = 0
                    error = "time_forfeit"
                    record.update(flagged_color=color, reason=flag(color)["reason"])
                record["clock_ms"] = clocks()
            if error is None:
                move, error, analysis = _parse_answer(board, response.text, structured=public_analysis,
                                                      san_lines=prompt_variant == "san",
                                                      allow_resignation=not position_only)
                if analysis:
                    record["analysis"] = analysis
            record["error"] = error
            if move is _RESIGN:
                record["resigned"] = True
            if error == "provider_refusal" and stop_details is not None:
                record["stop_details"] = stop_details
            await emit("attempt", ply, record)
            if move is _RESIGN:
                return finish({"status": "completed", "result": "0-1" if color == "white" else "1-0",
                               "reason": "resignation", "resigned_color": color})
            if error is None:
                break
            if error == "time_forfeit":
                return flag(color)
            if error not in ("format", "illegal", "provider_output_limit"):
                result = {"status": "interrupted", "result": "*", "reason": error}
                if error == "provider_refusal" and stop_details is not None:
                    result["stop_details"] = stop_details
                return finish(result)
            truncated |= error == "provider_output_limit"
            if attempt == MATCH_SETTINGS["max_attempts_per_ply"]:
                if truncated:
                    return finish({"status": "interrupted", "result": "*", "reason": error})
                return finish({"status": "completed", "result": "0-1" if color == "white" else "1-0",
                               "reason": "invalid_move", "error": error})

        before = board.copy(stack=True) if copy_before else None
        san, uci = board.san(move), move.uci()
        history.append(san if use_san_history else uci)
        board.push(move)
        await emit("move", ply, {"uci": uci, "san": san, "fen": board.fen(),
                                 "color": color, "model": model, "forced": forced,
                                 "move_ms": round((monotonic() - move_started) * 1000),
                                 "provider_ms": round(provider_seconds * 1000)})
        on_move(ply, before, move)
