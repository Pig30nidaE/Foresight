"""Bounded, reproducible comparisons over ordinary arena match snapshots."""

from __future__ import annotations

import math
import random
from collections import Counter
from statistics import mean, median
from typing import Annotated, Literal

import chess
from pydantic import BaseModel, Field, model_validator

from app.models.schemas import StoredText

from .opening_pool import draw_opening
from .play import Benchmark, DEFAULT_VARIANT, MATCH_SETTINGS, MAX_CALLS, PromptVariant


class Opening(BaseModel):
    start_fen: str | None = Field(default=None, max_length=128)
    moves: list[Annotated[str, Field(min_length=4, max_length=5)]] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def legal_position(self):
        self.start_fen = self.start_fen or chess.STARTING_FEN
        try:
            board = chess.Board(self.start_fen)
        except ValueError as exc:
            # python-chess includes the submitted position in parser errors.
            raise ValueError("Invalid starting position") from exc
        if not board.is_valid():
            raise ValueError("Invalid starting position")
        for move in self.moves:
            if board.is_game_over(claim_draw=True):
                raise ValueError("Opening continues after the game ended")
            try:
                parsed = chess.Move.from_uci(move)
            except ValueError as exc:
                raise ValueError("Invalid opening move") from exc
            if parsed not in board.legal_moves:
                raise ValueError("Illegal opening move")
            board.push(parsed)
        if board.is_game_over(claim_draw=True):
            raise ValueError("Starting position is already finished")
        return self


class StudyRequest(BaseModel):
    model_config = {"extra": "forbid"}

    white: StoredText = Field(min_length=1, max_length=100)
    black: StoredText = Field(min_length=1, max_length=100)
    mode: Literal["paired", "position"]
    benchmark: Benchmark = "timed"
    prompt_variants: list[PromptVariant] | None = Field(default=None, min_length=1, max_length=5)
    openings: list[Opening] | None = Field(default=None, min_length=1, max_length=8)
    opening_source: Literal["popular_top30"] | None = None
    max_calls: int = Field(ge=1, le=MAX_CALLS)

    @model_validator(mode="before")
    @classmethod
    def opening_selection(cls, value):
        if isinstance(value, dict):
            if "opening_source" in value:
                if value["opening_source"] != "popular_top30":
                    raise ValueError("Unknown opening source")
                if "openings" in value:
                    raise ValueError("Omit openings when using popular_top30")
                if value.get("mode") != "paired":
                    raise ValueError("popular_top30 requires paired mode")
            elif "openings" not in value or value["openings"] is None:
                raise ValueError("Provide openings or opening_source")
        return value

    @model_validator(mode="after")
    def distinct_models(self):
        if self.white == self.black:
            raise ValueError("Choose two different models")
        if self.prompt_variants is not None:
            if self.mode == "paired" and len(self.prompt_variants) != 1:
                raise ValueError("Use one shared prompt for both games of a pair")
            if len(set(self.prompt_variants)) != len(self.prompt_variants):
                raise ValueError("Choose each prompt variant only once")
        return self


def build_games(body: StudyRequest) -> list[dict]:
    if body.opening_source == "popular_top30":
        moves, metadata = draw_opening()
        openings = [Opening(moves=moves)]
    else:
        metadata = None
        openings = body.openings
    games = []
    variants = body.prompt_variants or [DEFAULT_VARIANT]
    max_calls = (min(body.max_calls, MATCH_SETTINGS["max_attempts_per_ply"])
                 if body.mode == "position" else body.max_calls)
    for index, opening in enumerate(openings):
        # Rotate the starting variant across positions so one prompt is not always first.
        for offset in range(len(variants)):
            variant = variants[(index + offset) % len(variants)]
            for white, black in ((body.white, body.black), (body.black, body.white)):
                game = {"white": white, "black": black, "start_fen": opening.start_fen,
                        "moves": list(opening.moves), "max_calls": max_calls, "prompt_variant": variant}
                if metadata is not None:
                    game["opening_draw"] = metadata.copy()
                games.append(game)
    return games


def _percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    index = (len(ordered) - 1) * q
    lo, hi = math.floor(index), math.ceil(index)
    return ordered[lo] + (ordered[hi] - ordered[lo]) * (index - lo)


def _interval(values: list[float]) -> dict:
    # Resample entire openings, never individual games or moves.
    if len(values) < 2:
        return {"low": None, "high": None, "samples": len(values), "method": "insufficient"}
    rng = random.Random(0)
    estimates = [mean(rng.choices(values, k=len(values))) for _ in range(2000)]
    return {"low": _percentile(estimates, .025), "high": _percentile(estimates, .975),
            "samples": len(values), "method": "opening_bootstrap_95"}


def _result(match: dict, model: str, finished: dict | None = None) -> float | None:
    if finished is None:
        finished = next((e.get("data", {}) for e in reversed(match.get("events", []))
                         if e.get("type") == "finished"), {})
    if finished.get("status") != "completed":
        return None
    result = finished.get("result")
    if result == "1/2-1/2":
        return .5
    if result not in ("1-0", "0-1"):
        return None
    winner = match.get("white") if result == "1-0" else match.get("black")
    return float(winner == model)


def _empty_model() -> dict:
    return {"first_attempts": 0, "legal_first_attempts": 0,
            "first_attempt_errors": {"format": 0, "illegal": 0},
            "output_limit_failures": 0, "retries": 0, "accepted_moves": 0,
            "interrupted_turns": 0, "completed_games": 0, "games": 0,
            "completed_cost": 0.0, "completed_cost_known": True,
            "completed_estimated_cost": 0.0, "completed_estimated_cost_known": True,
            "timings": {k: [] for k in ("latency", "queue", "headers", "first_event", "first_content", "move", "provider")},
            "tokens": {"input_tokens": 0, "output_tokens": 0, "reasoning_tokens": 0,
                                          "cached_input_tokens": 0, "cache_write_input_tokens": 0},
            "tokens_known": {"input_tokens": True, "output_tokens": True, "reasoning_tokens": True,
                             "cached_input_tokens": True, "cache_write_input_tokens": True},
            "retry_tokens": {"input_tokens": 0, "output_tokens": 0},
            "retry_tokens_known": {"input_tokens": True, "output_tokens": True},
            "retry_estimated_cost": 0.0, "retry_estimated_cost_known": True,
            "cost_total": 0.0, "cost_known": True,
            "estimated_cost_total": 0.0, "estimated_cost_known": True,
            "attempts": 0, "accuracies": [], "losses": [], "large_mistakes": 0,
            "wins": 0, "draws": 0, "loss_count": 0, "rule_forfeits": 0,
            "time_wins": 0, "time_losses": 0, "time_draws": 0}


def _record_timings(item, payload, fields):
    for key in fields:
        value = payload.get(f"{key}_ms")
        if type(value) in (int, float) and math.isfinite(value) and value >= 0:
            item["timings"][key].append(value)


def summarize(mode: str, matches: list[dict]) -> dict:
    if mode not in ("paired", "position"):
        raise ValueError("Unknown study mode")
    stats = _summarize(mode, matches)
    if mode == "position":
        groups = {}
        for match in matches:
            variant = match.get("settings", {}).get("prompt_variant")
            if variant:
                groups.setdefault(variant, []).append(match)
        if len(groups) > 1:
            stats["variants"] = {variant: _summarize(mode, games)["models"] for variant, games in groups.items()}
    return stats


def _summarize(mode: str, matches: list[dict]) -> dict:
    models = list(dict.fromkeys(model for m in matches for model in (m.get("white"), m.get("black")) if model))
    data = {model: _empty_model() for model in models}
    match_costs = []
    for match in matches:
        game_costs = {model: {"cost_usd": 0.0, "estimated_cost_usd": 0.0}
                      for model in (match.get("white"), match.get("black")) if model in data}
        moves = {e.get("ply"): e.get("data", {}) for e in match.get("events", [])
                 if e.get("type") == "move"}
        turns = Counter((e.get("ply"), e.get("data", {}).get("model"), e.get("data", {}).get("attempt"))
                        for e in match.get("events", []) if e.get("type") == "turn")
        attempts = Counter((e.get("ply"), e.get("data", {}).get("model"), e.get("data", {}).get("attempt"))
                           for e in match.get("events", []) if e.get("type") == "attempt")
        for (_, model, attempt), count in (turns - attempts).items():
            if count and model in data:
                item = data[model]
                item["attempts"] += count
                item["interrupted_turns"] += count
                item["first_attempts"] += count if attempt == 1 else 0
                item["retries"] += count if isinstance(attempt, int) and attempt > 1 else 0
                if isinstance(attempt, int) and attempt > 1:
                    item["retry_tokens_known"] = {key: False for key in item["retry_tokens"]}
                    item["retry_estimated_cost_known"] = False
                item["tokens_known"] = {key: False for key in item["tokens"]}
                item["cost_known"] = item["estimated_cost_known"] = False
                game_costs[model] = {"cost_usd": None, "estimated_cost_usd": None}
        finished = next((e.get("data", {}) for e in reversed(match.get("events", []))
                         if e.get("type") == "finished"), {})
        if finished.get("status") == "completed" and finished.get("reason") == "invalid_move":
            result = finished.get("result")
            loser = match.get("black") if result == "1-0" else match.get("white") if result == "0-1" else None
            if loser in data:
                data[loser]["rule_forfeits"] += 1
        for event in match.get("events", []):
            payload = event.get("data", {})
            if event.get("type") == "attempt" and payload.get("model") in data:
                item = data[payload["model"]]
                item["attempts"] += 1
                if payload.get("attempt") == 1 and not payload.get("resigned"):
                    item["first_attempts"] += 1
                    error = payload.get("error")
                    if "error" in payload and error is None:
                        item["legal_first_attempts"] += 1
                    elif error in item["first_attempt_errors"]:
                        item["first_attempt_errors"][error] += 1
                elif isinstance(payload.get("attempt"), int) and payload["attempt"] > 1:
                    item["retries"] += 1
                item["output_limit_failures"] += payload.get("error") == "provider_output_limit"
                _record_timings(item, payload, ("latency", "queue", "headers", "first_event", "first_content"))
                usage = payload.get("usage") or {}
                if isinstance(payload.get("attempt"), int) and payload["attempt"] > 1:
                    for key in item["retry_tokens"]:
                        value = usage.get(key)
                        if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                            item["retry_tokens"][key] += value
                        else:
                            item["retry_tokens_known"][key] = False
                    cost = usage.get("estimated_cost_usd")
                    if isinstance(cost, (int, float)) and not isinstance(cost, bool) and math.isfinite(cost) and cost >= 0:
                        item["retry_estimated_cost"] += cost
                    else:
                        item["retry_estimated_cost_known"] = False
                for key in item["tokens"]:
                    value = usage.get(key)
                    if isinstance(value, int) and not isinstance(value, bool) and value >= 0:
                        item["tokens"][key] += value
                    else:
                        item["tokens_known"][key] = False
                for field, total, known in (("cost_usd", "cost_total", "cost_known"),
                                             ("estimated_cost_usd", "estimated_cost_total", "estimated_cost_known")):
                    cost = usage.get(field)
                    if isinstance(cost, (int, float)) and not isinstance(cost, bool) and math.isfinite(cost) and cost >= 0:
                        item[total] += cost
                        if game_costs[payload["model"]][field] is not None:
                            game_costs[payload["model"]][field] += cost
                    else:
                        item[known] = False
                        game_costs[payload["model"]][field] = None
            elif event.get("type") == "move" and payload.get("model") in data and not payload.get("forced"):
                item = data[payload["model"]]
                item["accepted_moves"] += 1
                _record_timings(item, payload, ("move", "provider"))
            elif event.get("type") == "review" and payload.get("stage") == "final" and not payload.get("forced"):
                move = moves.get(event.get("ply"), {})
                model = move.get("model")
                if move.get("forced") or model not in data:
                    continue
                item = data[model]
                accuracy, loss = payload.get("accuracy"), payload.get("expected_loss")
                if isinstance(accuracy, (int, float)) and not isinstance(accuracy, bool) and math.isfinite(accuracy) and 0 <= accuracy <= 100:
                    item["accuracies"].append(accuracy)
                if isinstance(loss, (int, float)) and not isinstance(loss, bool) and math.isfinite(loss) and 0 <= loss <= 1:
                    item["losses"].append(loss)
                    item["large_mistakes"] += loss >= .2
        match_costs.append(game_costs)
        if mode == "paired":
            for model in game_costs:
                item = data[model]
                item["games"] += 1
                if _result(match, model, finished) is not None:
                    item["completed_games"] += 1
                    for field, total, known in (("cost_usd", "completed_cost", "completed_cost_known"),
                                                ("estimated_cost_usd", "completed_estimated_cost", "completed_estimated_cost_known")):
                        value = game_costs[model][field]
                        if value is None:
                            item[known] = False
                        else:
                            item[total] += value
            for model in (match.get("white"), match.get("black")):
                score = _result(match, model, finished)
                if model in data and score is not None:
                    data[model]["wins" if score == 1 else "draws" if score == .5 else "loss_count"] += 1
                    if finished.get("reason") in ("time_forfeit", "time_insufficient_material"):
                        data[model]["time_wins" if score == 1 else "time_draws" if score == .5 else "time_losses"] += 1

    output = {}
    for model, item in data.items():
        timings, accuracies, losses = item["timings"], item["accuracies"], item["losses"]
        latencies = timings["latency"]
        elapsed_ms = sum(latencies)
        games = item["wins"] + item["draws"] + item["loss_count"]
        output[model] = {
            "first_attempts": item["first_attempts"], "legal_first_attempts": item["legal_first_attempts"],
            "first_attempt_errors": item["first_attempt_errors"], "attempts": item["attempts"],
            "first_success_rate": item["legal_first_attempts"] / item["first_attempts"] if item["first_attempts"] else None,
            "output_limit_failures": item["output_limit_failures"], "retries": item["retries"],
            "retry_tokens": {key: value if item["retries"] and item["retry_tokens_known"][key] else None
                             for key, value in item["retry_tokens"].items()},
            "retry_estimated_cost": item["retry_estimated_cost"] if item["retries"] and item["retry_estimated_cost_known"] else None,
            "interrupted_turns": item["interrupted_turns"], "accepted_moves": item["accepted_moves"],
            "calls_per_move": item["attempts"] / item["accepted_moves"] if item["accepted_moves"] else None,
            "completion_rate": item["completed_games"] / item["games"] if item["games"] else None,
            "completed_games": item["completed_games"], "games": item["games"],
            "cost_per_move": item["cost_total"] / item["accepted_moves"] if item["accepted_moves"] and item["attempts"] and item["cost_known"] else None,
            "estimated_cost_per_move": item["estimated_cost_total"] / item["accepted_moves"] if item["accepted_moves"] and item["attempts"] and item["estimated_cost_known"] else None,
            "cost_per_completed_game": item["completed_cost"] / item["completed_games"] if item["completed_games"] and item["completed_cost_known"] else None,
            "estimated_cost_per_completed_game": item["completed_estimated_cost"] / item["completed_games"] if item["completed_games"] and item["completed_estimated_cost_known"] else None,
            **{f"{key}_median_ms": median(values) if values else None for key, values in timings.items()},
            "latency_p95_ms": _percentile(latencies, .95), "latency_samples": len(latencies),
            "move_p95_ms": _percentile(timings["move"], .95), "move_samples": len(timings["move"]),
            "effective_tokens_per_second": (1000 * item["tokens"]["output_tokens"] / elapsed_ms
                                            if elapsed_ms and len(latencies) == item["attempts"]
                                            and item["tokens_known"]["output_tokens"] else None),
            "tokens": {key: value if item["attempts"] and item["tokens_known"][key] else None for key, value in item["tokens"].items()},
            "cost": item["cost_total"] if item["attempts"] and item["cost_known"] else None,
            "estimated_cost": item["estimated_cost_total"] if item["attempts"] and item["estimated_cost_known"] else None,
            "accuracy": mean(accuracies) if accuracies else None, "accuracy_samples": len(accuracies),
            "expected_loss": mean(losses) if losses else None, "expected_loss_samples": len(losses),
            "large_mistakes": item["large_mistakes"],
            "large_mistake_rate": item["large_mistakes"] / len(losses) if losses else None,
            "wins": item["wins"], "draws": item["draws"], "losses": item["loss_count"],
            "rule_forfeits": item["rule_forfeits"],
            "time_wins": item["time_wins"], "time_losses": item["time_losses"], "time_draws": item["time_draws"],
            "score": (item["wins"] + item["draws"] * .5) / games if games else None,
        }
    pairs = []
    pair_costs = {"cost_usd": [], "estimated_cost_usd": []}
    if mode == "paired" and len(models) == 2:
        for index in range(0, len(matches) - 1, 2):
            a, b = matches[index:index + 2]
            if (a.get("white") != b.get("black") or a.get("black") != b.get("white")
                    or a.get("start_fen") != b.get("start_fen") or a.get("moves") != b.get("moves")):
                continue
            first, second = _result(a, models[0]), _result(b, models[0])
            if first is not None and second is not None:
                pairs.append((first + second) / 2)
                for field, costs in pair_costs.items():
                    values = [match_costs[i][model][field]
                              for i in (index, index + 1) for model in models]
                    costs.append(sum(values) if all(value is not None for value in values) else None)
    return {"mode": mode, "models": output, "paired_score_ci": _interval(pairs) if mode == "paired" else None,
            "paired_opening_cost": mean(pair_costs["cost_usd"]) if pair_costs["cost_usd"] and all(v is not None for v in pair_costs["cost_usd"]) else None,
            "paired_opening_estimated_cost": mean(pair_costs["estimated_cost_usd"]) if pair_costs["estimated_cost_usd"] and all(v is not None for v in pair_costs["estimated_cost_usd"]) else None,
            "paired_score_model": models[0] if mode == "paired" and models else None,
            "large_mistake_threshold": .2}
