"""The time of day, in Korea, at which a league starts its games."""
import sqlalchemy as sa
from alembic import op

revision = "20261218_arena_league_time"
down_revision = "20261218_arena_leagues"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("arena_leagues", sa.Column("starts_at", sa.Time, nullable=False, server_default="00:00"))


def downgrade():
    op.drop_column("arena_leagues", "starts_at")
