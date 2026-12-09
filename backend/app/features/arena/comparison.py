"""Bounded, reproducible comparisons over ordinary arena match snapshots."""

from __future__ import annotations

import math
import random
from collections import Counter
from statistics import mean, median
from typing import Annotated, Literal

import chess
from pydantic import BaseModel, Field, model_validator

from .opening_pool import popular_top30


class Opening(BaseModel):
    start_fen: str | None = Field(default=None, max_length=128)
    moves: list[Annotated[str, Field(min_length=4, max_length=5)]] = Field(default_factory=list, max_length=100)

    @model_validator(mode="after")
    def legal_position(self):
        try:
            self.start_fen = self.start_fen or chess.STARTING_FEN
            board = chess.Board(self.start_fen)
            if not board.is_valid():
                raise ValueError("Invalid starting position")
            for move in self.moves:
                if board.is_game_over(claim_draw=True):
                    raise ValueError("Opening continues after the game ended")
                parsed = chess.Move.from_uci(move)
                if parsed not in board.legal_moves:
                    raise ValueError("Illegal opening move")
                board.push(parsed)
            if board.is_game_over(claim_draw=True):
                raise ValueError("Starting position is already finished")
        except ValueError as exc:
            raise ValueError(f"Invalid opening: {exc}") from exc
        return self


class StudyRequest(BaseModel):
    model_config = {"extra": "forbid"}

    white: str = Field(min_length=1, max_length=100)
    black: str = Field(min_length=1, max_length=100)
    mode: Literal["paired", "position"]
    openings: list[Opening] | None = Field(default=None, min_length=1, max_length=8)
    opening_source: Literal["popular_top30"] | None = None
    max_calls: int = Field(ge=1, le=200)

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
        return self


def build_games(body: StudyRequest) -> list[dict]:
    if body.opening_source == "popular_top30":
        selected = random.choice(popular_top30())
        metadata = {key: selected[key] for key in ("name", "eco", "games", "rank", "since", "until")}
        openings = [Opening(moves=selected["moves"])]
    else:
        metadata = None
        openings = body.openings
    games = []
    for opening in openings:
        for white, black in ((body.white, body.black), (body.black, body.white)):
            game = {"white": white, "black": black, "start_fen": opening.start_fen,
                    "moves": list(opening.moves),
                    "max_calls": 1 if body.mode == "position" else body.max_calls}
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
            "latencies": [], "tokens": {"input_tokens": 0, "output_tokens": 0, "reasoning_tokens": 0},
            "tokens_known": {"input_tokens": True, "output_tokens": True, "reasoning_tokens": True},
            "cost_total": 0.0, "cost_known": True,
            "estimated_cost_total": 0.0, "estimated_cost_known": True,
            "attempts": 0, "accuracies": [], "losses": [], "large_mistakes": 0,
            "wins": 0, "draws": 0, "loss_count": 0, "rule_forfeits": 0,
            "time_wins": 0, "time_losses": 0, "time_draws": 0}


def summarize(mode: str, matches: list[dict]) -> dict:
    if mode not in ("paired", "position"):
        raise ValueError("Unknown study mode")
    models = list(dict.fromkeys(model for m in matches for model in (m.get("white"), m.get("black")) if model))
    data = {model: _empty_model() for model in models}
    for match in matches:
        moves = {e.get("ply"): e.get("data", {}).get("model") for e in match.get("events", [])
                 if e.get("type") == "move"}
        turns = Counter((e.get("ply"), e.get("data", {}).get("model"), e.get("data", {}).get("attempt"))
                        for e in match.get("events", []) if e.get("type") == "turn")
        attempts = Counter((e.get("ply"), e.get("data", {}).get("model"), e.get("data", {}).get("attempt"))
                           for e in match.get("events", []) if e.get("type") == "attempt")
        for (_, model, _), count in (turns - attempts).items():
            if count and model in data:
                item = data[model]
                item["tokens_known"] = {key: False for key in item["tokens"]}
                item["cost_known"] = item["estimated_cost_known"] = False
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
                if payload.get("answer_number", payload.get("attempt")) == 1:
                    item["first_attempts"] += 1
                    error = payload.get("error")
                    if "error" in payload and error is None:
                        item["legal_first_attempts"] += 1
                    elif error in item["first_attempt_errors"]:
                        item["first_attempt_errors"][error] += 1
                latency = payload.get("latency_ms")
                if isinstance(latency, (int, float)) and not isinstance(latency, bool) and math.isfinite(latency) and latency >= 0:
                    item["latencies"].append(latency)
                usage = payload.get("usage") or {}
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
                    else:
                        item[known] = False
            elif event.get("type") == "review" and payload.get("stage") == "final" and not payload.get("forced"):
                model = moves.get(event.get("ply"))
                if model not in data:
                    continue
                item = data[model]
                accuracy, loss = payload.get("accuracy"), payload.get("expected_loss")
                if isinstance(accuracy, (int, float)) and not isinstance(accuracy, bool) and math.isfinite(accuracy) and 0 <= accuracy <= 100:
                    item["accuracies"].append(accuracy)
                if isinstance(loss, (int, float)) and not isinstance(loss, bool) and math.isfinite(loss) and 0 <= loss <= 1:
                    item["losses"].append(loss)
                    item["large_mistakes"] += loss >= .2
        if mode == "paired":
            for model in (match.get("white"), match.get("black")):
                score = _result(match, model, finished)
                if model in data and score is not None:
                    data[model]["wins" if score == 1 else "draws" if score == .5 else "loss_count"] += 1
                    if finished.get("reason") in ("time_forfeit", "time_insufficient_material"):
                        data[model]["time_wins" if score == 1 else "time_draws" if score == .5 else "time_losses"] += 1

    output = {}
    for model, item in data.items():
        latencies, accuracies, losses = item["latencies"], item["accuracies"], item["losses"]
        games = item["wins"] + item["draws"] + item["loss_count"]
        output[model] = {
            "first_attempts": item["first_attempts"], "legal_first_attempts": item["legal_first_attempts"],
            "first_attempt_errors": item["first_attempt_errors"], "attempts": item["attempts"],
            "latency_median_ms": median(latencies) if latencies else None,
            "latency_p95_ms": _percentile(latencies, .95), "latency_samples": len(latencies),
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
    if mode == "paired" and len(models) == 2:
        for index in range(0, len(matches) - 1, 2):
            a, b = matches[index:index + 2]
            if (a.get("white") != b.get("black") or a.get("black") != b.get("white")
                    or a.get("start_fen") != b.get("start_fen") or a.get("moves") != b.get("moves")):
                continue
            first, second = _result(a, models[0]), _result(b, models[0])
            if first is not None and second is not None:
                pairs.append((first + second) / 2)
    return {"mode": mode, "models": output, "paired_score_ci": _interval(pairs) if mode == "paired" else None,
            "paired_score_model": models[0] if mode == "paired" and models else None,
            "large_mistake_threshold": .2}
