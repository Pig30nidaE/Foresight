"""Add inactive Vercel AI Gateway and Cerebras Arena model identities."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import insert

revision = "20261214_arena_gateway_providers"
down_revision = "20261213_arena_hosted_providers"
branch_labels = None
depends_on = None


def upgrade():
    table = sa.table(
        "arena_model_registry",
        sa.column("id", sa.String),
        sa.column("provider", sa.String),
        sa.column("api_model_id", sa.String),
        sa.column("reasoning_effort", sa.String),
        sa.column("active", sa.Boolean),
    )
    rows = [
        {"id": "vercel-nemotron-3.5-lightning-free", "provider": "vercel",
         "api_model_id": "nvidia/nemotron-3.5-lightning-free", "reasoning_effort": "medium", "active": False},
        {"id": "cerebras-qwen-3.8-27b", "provider": "cerebras", "api_model_id": "qwen-3.8-27b",
         "reasoning_effort": "medium", "active": False},
    ]
    op.execute(insert(table).values(rows).on_conflict_do_nothing(index_elements=[table.c.id]))


def downgrade():
    # A conflicting pre-existing identity is indistinguishable from a seed.
    # Keep both identities to avoid deleting operator data.
    pass
