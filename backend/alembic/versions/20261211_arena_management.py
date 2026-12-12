"""Persist Arena public content and manual schedules."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "20261211_arena_management"
down_revision = "20261210_merge_arena_review"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "arena_model_profiles",
        sa.Column("model_id", sa.String(100), primary_key=True),
        sa.Column("content", JSONB, nullable=False),
    )
    op.create_table(
        "arena_rules",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("content", JSONB, nullable=False),
        sa.CheckConstraint("id = 1", name="ck_arena_rules_singleton"),
    )
    op.create_table(
        "arena_schedules",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("white", sa.String(100), nullable=False),
        sa.Column("black", sa.String(100), nullable=False),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("note", sa.Text, nullable=False),
        sa.CheckConstraint("status IN ('draft', 'published', 'cancelled')", name="ck_arena_schedule_status"),
    )
    op.create_index("ix_arena_schedules_time_id", "arena_schedules", ["scheduled_at", "id"])
    for table in ("arena_model_profiles", "arena_rules", "arena_schedules"):
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")


def downgrade():
    op.drop_table("arena_schedules")
    op.drop_table("arena_rules")
    op.drop_table("arena_model_profiles")
