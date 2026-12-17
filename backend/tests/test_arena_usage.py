import asyncio
from datetime import date

import httpx
import pytest

from app.features.arena import store, usage

CLIENT = httpx.AsyncClient


def row(provider, model, *, day=date(2026, 12, 17), stored=False, cost=0, inputs=1_000_000, cached=0, outputs=1_000_000, unmetered=0):
    return {"provider": provider, "model": model, "day": day, "stored": stored, "requests": 2, "unmetered": unmetered,
            "input_tokens": inputs, "cached_tokens": cached, "output_tokens": outputs, "cost_usd": cost}


def test_summary_prefers_stored_costs_and_flags_models_without_a_price():
    found = {item["provider"]: item for item in usage.summarize([
        row("openai", "gpt-6.2-sol", stored=True, cost=1.5), row("openai", "gpt-6.2-sol"),
        row("baze", "qwen4-max", cached=500_000), row("vertex", "unknown-model", unmetered=1)])}
    assert found["openai"]["cost_usd"] == pytest.approx(1.5 + 12) and found["openai"]["requests"] == 4
    assert found["baze"]["cost_usd"] == pytest.approx(.75 + .0375 + 4.5) and not found["baze"]["unpriced"]
    assert found["vertex"]["unpriced"] and found["vertex"]["cost_usd"] == 0 and found["vertex"]["unmetered"] == 1


def test_price_changes_apply_from_their_day():
    before, after = (usage.list_cost("google", "gemini-3.8-flash", day, 0, 0, 1_000_000)
                     for day in (date(2026, 12, 31), date(2027, 1, 1)))
    assert (before, after) == (3.75, 7.5)


def test_ollama_account_is_cached_and_hides_failures(monkeypatch):
    calls, status = [], [200]

    def handle(request):
        calls.append(str(request.url))
        assert request.headers["authorization"] == "Bearer secret"
        if request.url.path == "/api/balance":
            return httpx.Response(status[0], json={"included": {"balance_usd": 59.5, "allowance_usd": 60, "period": {"until": "2027-01-17T00:00:00Z"}},
                                                   "purchased": {"balance_usd": 0}})
        return httpx.Response(200, json={"totals": {"request_count": 3, "usage_usd": .5, "groups": [
            {"model": "glm-5.4", "request_count": 3, "usage_usd": .5, "input_tokens": 1, "output_tokens": 2}]}})

    monkeypatch.setattr(httpx, "AsyncClient", lambda **kwargs: CLIENT(transport=httpx.MockTransport(handle), **kwargs))
    monkeypatch.setattr(usage, "_account_cache", {})
    monkeypatch.delenv("OLLAMA_API_KEY", raising=False)
    assert asyncio.run(usage.ollama_account("all")) is None
    monkeypatch.setenv("OLLAMA_API_KEY", "secret")
    first = asyncio.run(usage.ollama_account("all"))
    assert first == asyncio.run(usage.ollama_account("30d")) and len(calls) == 2
    assert (first["remaining_usd"], first["cost_usd"], first["models"][0]["model"]) == (59.5, .5, "glm-5.4")
    status[0] = 503
    assert asyncio.run(usage.ollama_account("7d")) == {"error": True}


def test_results_of_a_model_stay_together_after_it_moves_to_another_provider():
    def config(white, black, native):
        return {"white": white, "black": black, "moves": [], "start_fen": "", "max_calls": 200, "settings": {"prompt_variant": "visual"},
                "model_settings": {side: {"api_model_id": model} for side, model in native.items()}}
    games = [config("alibaba-qwen4-max", "old-sol", {"white": "qwen4-max"}),
             config("alibaba-qwen4-max", "sol", {"white": "qwen4-max", "black": "sol"}),
             config("solar", "baze-qwen4-max", {"white": "solar", "black": "qwen4-max"})]
    assert store.current_names(games) == {"alibaba-qwen4-max": "baze-qwen4-max", "baze-qwen4-max": "baze-qwen4-max",
                                          "old-sol": "old-sol", "sol": "sol", "solar": "solar"}
