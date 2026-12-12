"""Lower the default effort for K-EXAONE and Vercel Nemotron Lightning Free."""
import sqlalchemy as sa
from alembic import op

revision = "20261215_arena_low_effort"
down_revision = "20261214_arena_gateway_providers"
branch_labels = None
depends_on = None


def upgrade():
    table = sa.table(
        "arena_model_registry",
        sa.column("id", sa.String),
        sa.column("provider", sa.String),
        sa.column("api_model_id", sa.String),
        sa.column("reasoning_effort", sa.String),
    )
    identities = (
        ("k-exaone", "lg", "k-exaone"),
        ("vercel-nemotron-3.5-lightning-free", "vercel", "nvidia/nemotron-3.5-lightning-free"),
    )
    op.execute(table.update().where(
        sa.tuple_(table.c.id, table.c.provider, table.c.api_model_id).in_(identities),
        table.c.reasoning_effort == "medium",
    ).values(reasoning_effort="low"))


def downgrade():
    # An operator's explicit low setting is indistinguishable from the new default.
    pass
