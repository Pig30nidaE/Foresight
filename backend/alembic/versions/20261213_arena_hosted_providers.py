"""Add inactive Groq and NVIDIA Arena model identities."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import insert

revision = "20261213_arena_hosted_providers"
down_revision = "20261212_arena_registry"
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
        {"id": "groq-gpt-oss-120b", "provider": "groq", "api_model_id": "openai/gpt-oss-120b",
         "reasoning_effort": "medium", "active": False},
        {"id": "nemotron-3-ultra", "provider": "nvidia", "api_model_id": "nvidia/nemotron-3-ultra-550b-a55b",
         "reasoning_effort": "medium", "active": False},
    ]
    op.execute(insert(table).values(rows).on_conflict_do_nothing(index_elements=[table.c.id]))


def downgrade():
    # Preserve identities that an operator has since changed.
    op.execute("""DELETE FROM arena_model_registry
        WHERE reasoning_effort = 'medium' AND active = false AND (
            (id = 'groq-gpt-oss-120b' AND provider = 'groq' AND api_model_id = 'openai/gpt-oss-120b') OR
            (id = 'nemotron-3-ultra' AND provider = 'nvidia' AND api_model_id = 'nvidia/nemotron-3-ultra-550b-a55b')
        )""")
