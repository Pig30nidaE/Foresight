"""Prepaid or free credits entered by the operator, for providers that do not report a balance."""
import sqlalchemy as sa
from alembic import op

revision = "20261217_arena_credits"
down_revision = "20261215_arena_low_effort"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "arena_credits",
        sa.Column("provider", sa.String(32), primary_key=True),
        sa.Column("amount_usd", sa.Numeric(12, 4), nullable=False),
        sa.Column("since", sa.DateTime(timezone=True), nullable=False),
    )
    op.execute("ALTER TABLE arena_credits ENABLE ROW LEVEL SECURITY")


def downgrade():
    op.drop_table("arena_credits")
