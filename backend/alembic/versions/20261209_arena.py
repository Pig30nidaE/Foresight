"""Persist arena jobs and their ordered spectator events."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "20261209_arena"
down_revision = "20260410_0021"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "arena_matches",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("study_id", sa.Uuid), sa.Column("study_index", sa.Integer), sa.Column("mode", sa.String(16)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("status", sa.String(16), nullable=False), sa.Column("last_seq", sa.Integer, nullable=False),
        sa.Column("config", JSONB, nullable=False),
        sa.UniqueConstraint("study_id", "study_index", name="uq_arena_study_index"),
    )
    op.create_index("ix_arena_queue", "arena_matches", ["status", "created_at"])
    op.create_table(
        "arena_events",
        sa.Column("match_id", sa.Uuid, sa.ForeignKey("arena_matches.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("seq", sa.Integer, primary_key=True), sa.Column("type", sa.String(24), nullable=False),
        sa.Column("ply", sa.Integer, nullable=False),
        sa.Column("at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("data", JSONB, nullable=False),
    )
    # No direct Supabase/public table access: spectator reads go through the API.
    for table in ("arena_matches", "arena_events"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade():
    op.drop_table("arena_events")
    op.drop_table("arena_matches")
