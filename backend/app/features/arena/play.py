"""Neutral model-vs-model chess match execution."""

import asyncio
import json
import logging
import re
import unicodedata
from collections import deque
from time import monotonic
from typing import Literal

import chess

from . import providers
from .provider_adapters.common import capture_timing
from .provider_policy import RuntimeModel


logger = logging.getLogger(__name__)
# A 429 is rejected before generation, so unlike other failures it is safe to ask again.
RATE_LIMIT_DELAYS = (3, 8, 15, 30, 30)
CONNECTION_RETRIES = 1
_LOST_CONNECTION = ("provider_timeout", "provider_stream_interrupted")

Benchmark = Literal["timed", "strength"]
PromptVariant = Literal["baseline", "uci", "mixed", "san", "visual"]
MAX_CALLS = 200
OPENING_MOVE_SECONDS = 0.65
PROMPT_VERSION = "arena-situation-v20"
# These variants show and ask for moves as Nc3, so no origin square has to be copied.
_SAN_VARIANTS = ("san", "visual")
DEFAULT_VARIANT: PromptVariant = "baseline"
MATCH_SETTINGS = {
    "prompt_version": PROMPT_VERSION,
    "prompt_variant": DEFAULT_VARIANT,
    "benchmark": "timed",
    "max_calls": MAX_CALLS,
    "http_inactivity_timeout_seconds": providers.REQUEST_TIMEOUT_SECONDS,
    "token_reference": {"input_tokens": 30_000, "output_tokens": 60_000},
    "max_attempts_per_ply": 2,
    "time_control": {"initial_ms": 60 * 60_000, "increment_ms": 0},
}


def public_analysis_requested(variant: PromptVariant, model_settings: dict[str, RuntimeModel] | None) -> bool:
    # A different answer format for one side would skew both time and token comparisons.
    return variant == "visual" or bool(model_settings and any(
        m["provider"] in ("baze", "anthropic") for m in model_settings.values()
    ))


def _drawing_moves(board, legal):
    """Legal moves that end the game at once by repetition or the fifty-move rule."""
    position = board.copy()
    drawing = []
    for move in legal:
        position.push(move)
        if not position.is_checkmate() and (position.is_repetition(3) or position.is_fifty_moves()):
            drawing.append(move)
        position.pop()
    return drawing


def _pieces(board):
    """The position by piece, with what a FEN would also have said. Finding the legal moves is left to the model."""
    def side(color):
        men = [board.piece_at(square).symbol().upper() + chess.square_name(square)
               for kind in (chess.KING, chess.QUEEN, chess.ROOK, chess.BISHOP, chess.KNIGHT)
               for square in sorted(board.pieces(kind, color))]
        pawns = " ".join(map(chess.square_name, sorted(board.pieces(chess.PAWN, color))))
        return ", ".join([*men, f"pawns {pawns}"] if pawns else men)

    def castling(color):
        return " and ".join(name for name, allowed in (
            ("O-O", board.has_kingside_castling_rights(color)),
            ("O-O-O", board.has_queenside_castling_rights(color))) if allowed) or "none"

    lines = [f"White pieces: {side(chess.WHITE)}", f"Black pieces: {side(chess.BLACK)}",
             f"To move: {'White' if board.turn else 'Black'}",
             f"Castling rights: White {castling(chess.WHITE)}, Black {castling(chess.BLACK)}"]
    if board.has_legal_en_passant():
        lines.append(f"En passant square: {chess.square_name(board.ep_square)}")
    lines.append(f"Half-moves since the last capture or pawn move: {board.halfmove_clock}")
    return lines


def _prompt(board, color, clock, history, variant, *, public_analysis, drawing="", spent_ms=None,
            retry_after=None, illegal_move=None, ambiguous_move=None, allow_resignation=True):
    """The situation, the rules and the answer format. No role and no advice on how to think.

    Chess rules are assumed, and finding the legal moves is left to the model. Only what
    it cannot know is spelled out: clocks, automatic draws, resignation and repetition,
    which the recent moves alone do not show.
    """
    san = variant in _SAN_VARIANTS
    notation = "SAN" if san else "UCI"
    opponent = "black" if color == "white" else "white"
    # The opponent always made the last move, so the sides alternate back from there.
    sides = (color, opponent)
    recent = ", ".join(f"{sides[(len(history) - index) % 2].title()} {move}" for index, move in enumerate(history))
    situation = [*_pieces(board), f"Recent moves: {recent or '-'}"]
    # A third occurrence would have ended the game before reaching this point.
    if board.is_repetition(2):
        situation.append("This position has occurred twice.")
    rules = ["Standard chess rules apply. Illegal moves cannot be played."]
    if san:
        rules.append("Moves are written in standard algebraic notation (SAN). "
                     "If two pieces of the same kind can reach the square, say which, as in Nbd2 or R1e2.")
    if clock is not None:
        situation.append(f"Time left: you {clock[color] // 1000}s, opponent {clock[opponent] // 1000}s")
        if spent_ms is not None:
            situation.append(f"Time spent on your last move: {round(spent_ms / 1000)}s")
        rules += ["The clock of the side to move runs while it thinks. No time is added.",
                  "A side whose clock reaches 0 loses, even in a winning position. "
                  "It is a draw if the opponent lacks mating material."]
    # Saying so up front lets the better side avoid the draw instead of shuffling into it.
    if drawing:
        situation.append(f"Moves that draw immediately: {drawing}")
    rules.append("Threefold repetition and the 50-move rule are automatic draws.")
    if allow_resignation:
        rules.append("Resignation is allowed.")

    if public_analysis:
        scope = "one for your choice and one alternative" if variant == "visual" else "preferably just one"
        answer = [f'Return only JSON:\n{{"move":"{notation}","lines":[["{notation}","{notation}"]],'
                  '"comment":"brief chess annotation"}',
                  "- move: the move you play.",
                  f"- lines: optional. Short pairs of a legal move and a legal opponent reply, {scope}. "
                  "Omit uncertain lines.",
                  "- comment: optional. A position comment for spectators."]
        resign = '{"move":"GG"}'
    else:
        answer, resign = [f"Return only a legal move in {notation}."], "GG"
    if allow_resignation:
        answer.append(f"To resign: {resign}")
    if retry_after == "provider_output_limit":
        answer.append("Your previous answer was cut off before it was complete.")
    elif retry_after:
        # Each request is independent, so the model cannot know what it answered unless told.
        # Why the move is illegal is left to the model, like finding the legal moves.
        if retry_after == "illegal":
            fault = f"You answered {illegal_move}, which is illegal in this position and was not played."
        elif ambiguous_move:
            fault = f"You answered {ambiguous_move}, which more than one of your pieces can play, so it was not played."
        else:
            fault = "Your previous answer was not in the required format."
        answer.append(f"{fault} Another invalid answer loses the game.")
    return "\n".join(["[Situation]", *situation, "", "[Rules]", *(f"- {rule}" for rule in rules),
                      "", "[Answer]", *answer])


_UCI = re.compile(r"[a-h][1-8][a-h][1-8][qrbn]?")


def _parse_move(board, answer):
    """The move, or the rejected answer and its error, so the retry can name it."""
    # Never extract a move from analysis, a list, or an ambiguous SAN answer.
    text = answer.strip()
    if text.startswith("`") and text.endswith("`"):
        text = text[1:-1]
    try:
        if _UCI.fullmatch(text):
            move = chess.Move.from_uci(text)
            if move not in board.legal_moves:
                return text, "illegal"
        else:
            move = board.parse_san(text)
    except ValueError as exc:
        # python-chess only tells these cases apart in the message.
        reason = str(exc).split(" ", 1)[0]
        return (text, reason) if reason in ("illegal", "ambiguous") else (None, "format")
    return (move, None) if move else (text, "illegal")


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
        return move, error, None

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
        # Not can_claim_*: those are already true when some legal move would merely reach the draw.
        ("fifty_moves", board.is_fifty_moves),
        ("threefold_repetition", lambda: board.is_repetition(3)),
    ):
        if check():
            return {"status": "completed", "result": "1/2-1/2", "reason": reason}
    return None


async def _request(model, prompt, options, emit, ply, seconds, on_retry=None):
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
    failures, timing = [], {}
    dropped = 0  # a lost or silent connection gets one more try
    try:
        for delay in (*RATE_LIMIT_DELAYS, None):
            attempted, excluded_before = monotonic(), excluded
            detail = None
            try:
                left = None if seconds is None else max(0, seconds - (attempted - started - excluded))
                async with asyncio.timeout(left) as timer:
                    with capture_timing() as timing:
                        response = await providers.request_move(model, prompt, summary, **options)
                break
            except TimeoutError:
                if timer.expired():
                    if "headers_ms" in timing or not providers.accepts_at_once(options.get("configuration")):
                        error = "time_forfeit"
                        break
                    detail = "no_response"  # never reached the model, so it cannot lose on time
                reason = "provider_timeout"
            except providers.OutputBudgetExceeded as exc:
                response, error = exc, "provider_output_limit"
                break
            except providers.ProviderInterrupted as exc:
                reason, detail, stop_details = str(exc), exc.detail, exc.stop_details
            finally:
                timer = None
            failures.append({"reason": reason, "elapsed_ms": round((monotonic() - attempted) * 1000),
                             **({"detail": detail} if detail else {})})
            lost = reason in _LOST_CONNECTION and dropped < CONNECTION_RETRIES
            if not (lost or reason == "provider_rate_limit") or delay is None:
                error = reason
                break
            dropped += lost
            if last_flush or buffered:
                buffered.append("\n\n")
                await flush()
            logger.warning("Arena %s for %s; retrying in %ss", reason, model, delay)
            if on_retry:
                await on_retry("waiting", reason)
            await asyncio.sleep(delay)
            if on_retry:
                await on_retry("asking", reason)
            # Neither the failed request nor the wait is thinking time.
            excluded = excluded_before + monotonic() - attempted
    finally:
        elapsed = monotonic() - started - excluded
        await flush()
    return response, error, elapsed, stop_details, {"failures": failures, "timing": timing}


async def play(
    white, black, start_fen, moves, max_calls, emit, on_move, *,
    time_control=None, model_settings: dict[str, RuntimeModel] | None = None,
    position_only=False, prompt_variant: PromptVariant = DEFAULT_VARIANT, resume=None, auto_opening=False,
) -> dict:
    """Play from a starting position and its complete UCI history.

    `resume` is recovery.progress(): the moves, clocks and attempts of an earlier run.
    """
    if not 1 <= max_calls <= MAX_CALLS:
        raise ValueError("max_calls out of range")
    auto_opening = auto_opening and resume is None  # already shown before the interruption
    board = chess.Board(start_fen) if start_fen else chess.Board()
    public_analysis = public_analysis_requested(prompt_variant, model_settings)
    use_san_history = prompt_variant in ("mixed", *_SAN_VARIANTS)
    history = deque(maxlen=8)
    if resume:
        moves = [*moves, *resume["moves"]]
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

    calls = resume["calls"] if resume else 0
    ply = len(resume["moves"]) if resume else 0
    errors = resume["errors"] if resume else []
    illegal_move = resume["illegal_move"] if resume else None
    ambiguous_move = resume["ambiguous_move"] if resume else None
    remaining = ({"white": float(time_control["initial_ms"]), "black": float(time_control["initial_ms"])}
                 if time_control is not None else None)
    if remaining is not None and resume and resume["clock_ms"]:
        remaining = {color: float(resume["clock_ms"][color]) for color in remaining}
    spent = dict(resume["spent_ms"]) if resume else {}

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
        turn_clock = remaining[color] if remaining is not None else None
        legal = sorted(board.legal_moves, key=chess.Move.uci)
        forced = len(legal) == 1
        move = legal[0] if forced else None
        if not forced:
            describe = board.san if prompt_variant in _SAN_VARIANTS else chess.Move.uci
            drawing = " ".join(map(describe, _drawing_moves(board, legal)))
            configuration = model_settings[color] if model_settings is not None else None
            # The match clock is the only total deadline. HTTP inactivity still applies.
            options = {"total_timeout": None}
            if configuration is not None:
                options["configuration"] = configuration
            attempt = len(errors)
            if attempt >= MATCH_SETTINGS["max_attempts_per_ply"]:
                attempt = 0
            retry_after = errors[-1] if attempt else None
            errors = []

        while move is None:
            if calls >= max_calls:
                return finish({"status": "limit", "result": "*", "reason": "call_limit"})
            if remaining is not None and remaining[color] <= 0:
                return flag(color)
            attempt += 1
            clock = clocks() if remaining is not None else None
            prompt = _prompt(board, color, clock, history, prompt_variant,
                             public_analysis=public_analysis, drawing=drawing, spent_ms=spent.get(color),
                             retry_after=retry_after, illegal_move=illegal_move, ambiguous_move=ambiguous_move,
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

                async def on_retry(state, reason):
                    # Failed requests are free, so the clock still reads as it did when the turn began.
                    await emit("retry", ply, {"state": state, "reason": reason, "color": color,
                                              **({"clock_ms": clock} if clock is not None else {})})
                response, error, elapsed, stop_details, trace = await _request(
                    model, prompt, options, emit, ply, seconds, on_retry)
            finally:
                # Cancellation can arrive while publishing the turn, before dispatch.
                providers.release_capacity()
            provider_seconds += elapsed
            record.update(trace["timing"])
            if response is not None:
                record.update(latency_ms=response.latency_ms, usage=response.usage, version=response.version)
            else:
                record["latency_ms"] = round(elapsed * 1000)
            if remaining is not None:
                # A request the provider failed costs nothing, even when it ends the match.
                if error in (None, "time_forfeit", "provider_output_limit"):
                    remaining[color] = max(0, remaining[color] - elapsed * 1000)
                if remaining[color] <= 0 or error == "time_forfeit":
                    remaining[color] = 0
                    error = "time_forfeit"
                    record.update(flagged_color=color, reason=flag(color)["reason"])
                record["clock_ms"] = clocks()
            if error is None:
                move, error, analysis = _parse_answer(board, response.text, structured=public_analysis,
                                                      san_lines=prompt_variant in _SAN_VARIANTS,
                                                      allow_resignation=not position_only)
                if analysis:
                    record["analysis"] = analysis
                ambiguous_move = None
                if error == "illegal":
                    record["illegal_move"] = illegal_move = move
                elif error == "ambiguous":
                    # Counted as a format error: the notation is incomplete, not the move wrong.
                    record["ambiguous_move"] = ambiguous_move = move
                    error = "format"
                if error:
                    move = None
            record["error"] = error
            if trace["failures"]:
                record["failures"] = trace["failures"]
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
            retry_after = error
            if attempt == MATCH_SETTINGS["max_attempts_per_ply"]:
                # Running out of output is the model's own failure too, so it loses instead of voiding the game.
                return finish({"status": "completed", "result": "0-1" if color == "white" else "1-0",
                               "reason": "invalid_move", "error": error})

        if remaining is not None:
            spent[color] = turn_clock - remaining[color]
        before = board.copy(stack=True)
        san, uci = board.san(move), move.uci()
        history.append(san if use_san_history else uci)
        board.push(move)
        await emit("move", ply, {"uci": uci, "san": san, "fen": board.fen(),
                                 "color": color, "model": model, "forced": forced,
                                 "move_ms": round((monotonic() - move_started) * 1000),
                                 "provider_ms": round(provider_seconds * 1000)})
        on_move(ply, before, move)
