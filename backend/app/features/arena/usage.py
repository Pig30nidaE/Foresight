"""What the matches used and cost per provider, and how much credit is left."""
import asyncio
from datetime import date, datetime, timedelta, timezone
import os
import time
from typing import Literal

import httpx
from pydantic import AwareDatetime, BaseModel, ConfigDict, Field
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert

from app.db.base import Base
from .provider_adapters.common import _PRICING
from .provider_policy import PROVIDER_COMPANIES
from .store import events, matches

Period = Literal["24h", "7d", "30d", "all"]
_LENGTH = {"24h": timedelta(hours=24), "7d": timedelta(days=7), "30d": timedelta(days=30)}

credits = sa.Table(
    "arena_credits", Base.metadata,
    sa.Column("provider", sa.String(32), primary_key=True),
    sa.Column("amount_usd", sa.Numeric(12, 4), nullable=False),
    sa.Column("since", sa.DateTime(timezone=True), nullable=False),
)

# USD per million input, cached input and output tokens, from the day each price starts.
# Only for requests whose cost was not stored with the match. Checked on 2026-12-17.
_START = date.min
_LIST_PRICES = {
    **{key: ((_START, *price),) for key, price in _PRICING.items()},
    ("anthropic", "claude-opus-5-5"): ((_START, 4, .2, 20),),
    ("anthropic", "claude-sonnet-5-5"): ((_START, 2, .1, 10),),
    ("google", "gemini-3.8-flash"): ((_START, .75, .075, 3.75), (date(2027, 1, 1), 1.5, .15, 7.5)),
    ("google", "gemini-4-hydrogen"): ((_START, 1.5, .075, 7.5),),
    ("vertex", "gemini-3.8-flash"): ((_START, .75, .075, 3.75), (date(2027, 1, 1), 1.5, .15, 7.5)),
    ("vertex", "grok-4.7"): ((_START, 2, .5, 6),),
    ("baze", "qwen4-max"): ((_START, 1.5, .075, 4.5),),
    ("upstage", "solar-mini-4-5"): ((_START, .1, .01, .4),),
    ("upstage", "solar-pro-4"): ((_START, .3, .06, 1.2),),
    ("ollama", "minimax-m3.1-flash"): ((_START, .15, .015, .6),),
    ("ollama", "deepseek-v4.1-flash:1214"): ((_START, .3, .006, 1.2),),  # half of this off-peak
}


class CreditInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    amount_usd: float | None = Field(ge=0, le=1_000_000, allow_inf_nan=False)  # None removes the entry
    since: AwareDatetime


def list_cost(provider: str, model: str, day: date, inputs: int, cached: int, outputs: int) -> float | None:
    prices = [price for price in _LIST_PRICES.get((provider, model), ()) if price[0] <= day]
    if not prices:
        return None
    _, full, reused, written = prices[-1]
    return ((inputs - cached) * full + cached * reused + outputs * written) / 1_000_000


def summarize(rows) -> list[dict]:
    """One entry per provider with its models, most expensive first."""
    providers = {}
    for row in rows:
        provider, model = row["provider"] or "unknown", row["model"]
        entry = providers.setdefault(provider, {}).setdefault(model, {
            "model": model, "requests": 0, "unmetered": 0, "input_tokens": 0, "output_tokens": 0,
            "cost_usd": 0.0, "unpriced": False})
        entry["requests"] += row["requests"]
        entry["unmetered"] += row["unmetered"]
        entry["input_tokens"] += row["input_tokens"]
        entry["output_tokens"] += row["output_tokens"]
        cost = row["cost_usd"] if row["stored"] else list_cost(
            provider, model, row["day"], row["input_tokens"], row["cached_tokens"], row["output_tokens"])
        if cost is None:
            entry["unpriced"] = True
        else:
            entry["cost_usd"] += float(cost)
    result = []
    for provider, models in providers.items():
        items = sorted(models.values(), key=lambda item: (-item["cost_usd"], item["model"]))
        result.append({"provider": provider, "label": PROVIDER_COMPANIES.get(provider, provider), "models": items,
                       **{key: sum(item[key] for item in items)
                          for key in ("requests", "unmetered", "input_tokens", "output_tokens", "cost_usd")},
                       "unpriced": any(item["unpriced"] for item in items)})
    return sorted(result, key=lambda item: (-item["cost_usd"], item["provider"]))


async def load(conn, since: datetime | None = None, provider: str | None = None) -> list[dict]:
    """Totals of the answered requests. Failed connections report no usage and are not in the match log."""
    data = events.c.data
    used, settings = data["usage"], matches.c.config["model_settings"][data["color"].astext]
    number = lambda key: sa.func.coalesce(sa.func.sum(sa.cast(used[key].astext, sa.Numeric)), 0)  # noqa: E731
    stored = used["estimated_cost_usd"].astext.is_not(None)
    query = (sa.select(settings["provider"].astext.label("provider"),
                       sa.func.coalesce(settings["api_model_id"].astext, data["model"].astext).label("model"),
                       sa.cast(sa.func.timezone("UTC", events.c.at), sa.Date).label("day"), stored.label("stored"),
                       sa.func.count().label("requests"),
                       sa.func.count().filter(used["output_tokens"].astext.is_(None)).label("unmetered"),
                       number("input_tokens").label("input_tokens"), number("cached_input_tokens").label("cached_tokens"),
                       number("output_tokens").label("output_tokens"), number("estimated_cost_usd").label("cost_usd"))
             .join(matches, matches.c.id == events.c.match_id).where(events.c.type == "attempt"))
    if since is not None:
        query = query.where(events.c.at >= since)
    if provider is not None:
        query = query.where(settings["provider"].astext == provider)
    rows = (await conn.execute(query.group_by(*(sa.text(str(index)) for index in range(1, 5))))).mappings()
    whole = ("requests", "unmetered", "input_tokens", "cached_tokens", "output_tokens")
    return [{**row, **{key: int(row[key]) for key in whole}} for row in rows]


async def overview(conn, period: Period) -> dict:
    since = None if period == "all" else datetime.now(timezone.utc) - _LENGTH[period]
    balances = []
    for row in (await conn.execute(sa.select(credits).order_by(credits.c.provider))).all():
        found = summarize(await load(conn, row.since, row.provider))
        spent = found[0]["cost_usd"] if found else 0.0
        balances.append({"provider": row.provider, "amount_usd": float(row.amount_usd), "since": row.since.isoformat(),
                         "spent_usd": spent, "remaining_usd": float(row.amount_usd) - spent,
                         "unpriced": bool(found) and found[0]["unpriced"]})
    return {"period": period, "providers": summarize(await load(conn, since)), "credits": balances}


async def put_credit(conn, provider: str, value: CreditInput):
    if value.amount_usd is None:
        await conn.execute(credits.delete().where(credits.c.provider == provider))
        return
    statement = insert(credits).values(provider=provider, **value.model_dump())
    await conn.execute(statement.on_conflict_do_update(
        index_elements=[credits.c.provider],
        set_={"amount_usd": statement.excluded.amount_usd, "since": statement.excluded.since}))


_account_cache: dict[str, tuple[float, dict]] = {}


async def ollama_account(period: Period) -> dict | None:
    """Ollama's own figures, which also cover calls made outside matches. None without a key."""
    key = os.getenv("OLLAMA_API_KEY", "").strip()
    if not key:
        return None
    span = "30d" if period == "all" else period  # the longest range Ollama offers
    cached = _account_cache.get(span)
    if cached and time.monotonic() - cached[0] < 60:  # they allow 10 requests a minute
        return cached[1]
    try:
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=False, headers={"Authorization": f"Bearer {key}"}) as client:
            balance, used = await asyncio.gather(
                client.get("https://ollama.com/api/balance"),
                client.get("https://ollama.com/api/usage", params={"range": span, "group_by": "model"}))
        included, totals = balance.raise_for_status().json(), used.raise_for_status().json()["totals"]
        plan = included.get("included") or {}
        result = {"range": span, "remaining_usd": plan.get("balance_usd"), "allowance_usd": plan.get("allowance_usd"),
                  "resets_at": (plan.get("period") or {}).get("until"),
                  "purchased_usd": (included.get("purchased") or {}).get("balance_usd"),
                  "requests": totals["request_count"], "cost_usd": totals["usage_usd"],
                  "models": [{"model": item["model"], "requests": item["request_count"], "cost_usd": item["usage_usd"],
                              "input_tokens": item.get("input_tokens"), "output_tokens": item.get("output_tokens")}
                             for item in totals.get("groups") or []]}
    except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError):
        return {"error": True}
    _account_cache[span] = (time.monotonic(), result)
    return result
