"""Persist Arena model identities and requested availability."""
import sqlalchemy as sa
from alembic import op

revision = "20261212_arena_registry"
down_revision = "20261211_arena_management"
branch_labels = None
depends_on = None


def upgrade():
    table = op.create_table(
        "arena_model_registry",
        sa.Column("ordinal", sa.BigInteger, sa.Identity(), nullable=False, unique=True),
        sa.Column("id", sa.String(100), primary_key=True),
        sa.Column("provider", sa.String(32), nullable=False),
        sa.Column("api_model_id", sa.String(100), nullable=False),
        sa.Column("reasoning_effort", sa.String(16), nullable=False),
        sa.Column("active", sa.Boolean, nullable=False),
        sa.CheckConstraint("reasoning_effort IN ('low', 'medium', 'high')", name="ck_arena_registry_effort"),
    )
    models = (
        ("gpt-6.1-terra", "openai"), ("gpt-6-luna", "openai"),
        ("gpt-6.2-sol", "openai"), ("gpt-6.2-astra", "openai"),
        ("claude-fable-5-2", "anthropic"), ("claude-opus-5-5", "anthropic"),
        ("claude-sonnet-5-5", "anthropic"), ("claude-haiku-5-5", "anthropic"),
        ("gemini-4-carbon", "google"), ("gemini-4-neon", "google"),
        ("gemini-4-hydrogen", "google"), ("gemini-3.8-flash", "google"),
        ("qwen3.8-max", "alibaba"), ("MiniMax-M3.1-Flash", "minimax"),
        ("k-exaone", "lg"), ("glm-5.3-flash", "zhipu"),
    )
    op.bulk_insert(table, [{"id": name, "provider": provider, "api_model_id": name,
                            "reasoning_effort": "medium", "active": provider == "openai"}
                           for name, provider in models])
    op.execute("ALTER TABLE arena_model_registry ENABLE ROW LEVEL SECURITY")


def downgrade():
    op.drop_table("arena_model_registry")
