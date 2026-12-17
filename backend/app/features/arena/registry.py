"""Persistent model identities and effective provider availability."""
import hashlib

import sqlalchemy as sa
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.dialects.postgresql import insert

from app.db.base import Base
from .provider_policy import Effort, Provider, PROVIDER_COMPANIES, PROVIDERS, provider_access, valid_api_model_id

registry = sa.Table(
    "arena_model_registry", Base.metadata,
    sa.Column("ordinal", sa.BigInteger, sa.Identity(), nullable=False, unique=True),
    sa.Column("id", sa.String(100), primary_key=True),
    sa.Column("provider", sa.String(32), nullable=False),
    sa.Column("api_model_id", sa.String(100), nullable=False),
    sa.Column("reasoning_effort", sa.String(16), nullable=False),
    sa.Column("active", sa.Boolean, nullable=False),
    sa.CheckConstraint("reasoning_effort IN ('low', 'medium', 'high')", name="ck_arena_registry_effort"),
)

# Kept separately from the migration so migrations never depend on mutable app code.
DEFAULT_MODELS = (
    ("gpt-6.1-terra", "openai"), ("gpt-6-luna", "openai"),
    ("gpt-6.2-sol", "openai"), ("gpt-6.2-astra", "openai"),
    ("claude-fable-5-2", "anthropic"), ("claude-opus-5-5", "anthropic"),
    ("claude-sonnet-5-5", "anthropic"), ("claude-haiku-5-5", "anthropic"),
    ("gemini-4-carbon", "google"), ("gemini-4-neon", "google"),
    ("gemini-4-hydrogen", "google"), ("gemini-3.8-flash", "google"),
    ("qwen3.8-max", "alibaba"), ("MiniMax-M3.1-Flash", "minimax"),
    ("k-exaone", "lg"), ("glm-5.3-flash", "zhipu"),
)
DEFAULT_ROWS = tuple({"id": name, "provider": provider, "api_model_id": name,
                      "reasoning_effort": "low" if name == "k-exaone" else "medium",
                      "active": provider == "openai"}
                     for name, provider in DEFAULT_MODELS) + (
    {"id": "groq-gpt-oss-120b", "provider": "groq", "api_model_id": "openai/gpt-oss-120b",
     "reasoning_effort": "medium", "active": False},
    {"id": "nemotron-3-ultra", "provider": "nvidia", "api_model_id": "nvidia/nemotron-3-ultra-550b-a55b",
     "reasoning_effort": "medium", "active": False},
    {"id": "vercel-nemotron-3.5-lightning-free", "provider": "vercel",
     "api_model_id": "nvidia/nemotron-3.5-lightning-free", "reasoning_effort": "low", "active": False},
    {"id": "cerebras-qwen-3.8-27b", "provider": "cerebras", "api_model_id": "qwen-3.8-27b",
     "reasoning_effort": "medium", "active": False},
)


class ModelRegistrationInput(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    provider: Provider
    api_model_id: str = Field(min_length=1, max_length=100)  # its shape depends on the provider, checked below
    reasoning_effort: Effort
    active: bool

    @model_validator(mode="after")
    def validate_api_model_id(self):
        if not valid_api_model_id(self.provider, self.api_model_id):
            raise ValueError("Invalid API model ID for provider")
        return self


class RuntimeInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    reasoning_effort: Effort
    active: bool | None = None


class ActivationInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    active: bool


def effective(row):
    model = {key: row[key] for key in ("id", "provider", "api_model_id", "reasoning_effort", "active")}
    _, _, reason = provider_access(model["provider"], model["api_model_id"], model["reasoning_effort"])
    if reason is None and not model["active"]:
        reason = "Model is not active"
    return {**model, "enabled": reason is None, "reason": reason}


async def model_catalog(conn):
    query = sa.select(registry).order_by(registry.c.ordinal)
    return [effective(row) for row in (await conn.execute(query)).mappings()]


def _encoded_model_id(provider: str, api_model_id: str, digest: bytes) -> str:
    stem = f"{provider}-{api_model_id.replace('/', '-').replace(':', '-')}"
    suffix = "--" + digest[:8].hex()
    return stem[:100 - len(suffix)] + suffix


def model_id(provider: str, api_model_id: str, *, digest: bytes | None = None) -> str:
    plain = f"{provider}-{api_model_id}"
    # Reserve the double dash for IDs that need encoding.
    if len(plain) <= 100 and "/" not in plain and ":" not in plain and "--" not in plain:
        return plain
    if digest is None:
        digest = hashlib.sha256(f"{provider}\0{api_model_id}".encode()).digest()
    return _encoded_model_id(provider, api_model_id, digest)


async def register(conn, value):
    # Serialize all registrations for the same provider/native identity, including
    # legacy aliases that predate deterministic IDs.
    digest = hashlib.sha256(f"{value.provider}\0{value.api_model_id}".encode()).digest()
    lock_key = int.from_bytes(digest[:8], "big", signed=True)
    await conn.execute(sa.select(sa.func.pg_advisory_xact_lock(lock_key)))
    existing = await conn.scalar(sa.select(registry.c.id).where(
        registry.c.provider == value.provider, registry.c.api_model_id == value.api_model_id).limit(1))
    if existing is not None:
        return None
    primary = model_id(value.provider, value.api_model_id, digest=digest)
    stmt = (insert(registry).values(**value.model_dump())
            .on_conflict_do_nothing(index_elements=[registry.c.id]).returning(registry))
    row = (await conn.execute(stmt.values(id=primary))).mappings().first()
    if row is None:
        # A manually assigned legacy ID may already occupy the readable name.
        encoded = _encoded_model_id(value.provider, value.api_model_id, digest)
        if encoded != primary:
            row = (await conn.execute(stmt.values(id=encoded))).mappings().first()
    return effective(row) if row else None


async def _change_runtime(conn, model_id, changes, *, require_ready=False):
    row = (await conn.execute(sa.select(registry).where(registry.c.id == model_id).with_for_update())).mappings().first()
    if row is None:
        return None
    if changes.get("active"):
        if row["provider"] not in PROVIDERS:
            raise ValueError("Provider adapter is not supported")
        if require_ready:
            _, _, reason = provider_access(row["provider"], row["api_model_id"], row["reasoning_effort"])
            if reason is not None:
                raise ValueError(reason)
    updated = await conn.execute(registry.update().where(registry.c.id == model_id).values(**changes).returning(registry))
    return effective(updated.mappings().one())


async def update_runtime(conn, model_id, value: RuntimeInput):
    return await _change_runtime(conn, model_id, value.model_dump(exclude_none=True))


async def set_activation(conn, model_id, active: bool):
    return await _change_runtime(conn, model_id, {"active": active}, require_ready=True)


def default_profile(model):
    return {"display_name": model["id"], "company": PROVIDER_COMPANIES[model["provider"]], "description": "", "traits": [], "released": None}
