"""Private analysis studies, distinct from published community articles."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261219_lab_studies"
down_revision = "20261219_profile_reviews"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "lab_studies",
        sa.Column("id", postgresql.UUID(), primary_key=True),
        sa.Column("user_id", postgresql.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("pgn", sa.Text(), nullable=False),
        sa.Column("path", postgresql.JSONB(), nullable=False),
        sa.Column("fen", sa.String(120), nullable=False),
        sa.Column("opening", sa.String(300)),
        sa.Column("variation_count", sa.Integer(), nullable=False),
        sa.Column("annotation_count", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_lab_studies_user_updated", "lab_studies", ["user_id", "updated_at", "id"])
    op.execute("ALTER TABLE lab_studies ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("lab_studies")
