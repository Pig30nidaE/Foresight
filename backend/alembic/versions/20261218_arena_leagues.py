"""Leagues that the operator registers and the worker plays out on its own."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "20261218_arena_leagues"
down_revision = "20261217_arena_credits"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "arena_leagues",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("models", JSONB, nullable=False),
        sa.Column("games_per_pair", sa.SmallInteger, nullable=False),
        sa.Column("benchmark", sa.String(16), nullable=False),
        sa.Column("starts_on", sa.Date, nullable=False),
        sa.Column("ends_on", sa.Date, nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("status IN ('draft', 'running', 'paused')", name="ck_arena_league_status"),
    )
    op.execute("ALTER TABLE arena_leagues ENABLE ROW LEVEL SECURITY")


def downgrade():
    op.drop_table("arena_leagues")
