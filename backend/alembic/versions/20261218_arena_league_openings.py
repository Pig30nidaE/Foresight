"""The openings the operator chose for a league; none means drawing from the popular 30."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "20261218_arena_league_openings"
down_revision = "20261218_arena_league_time"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("arena_leagues", sa.Column("openings", JSONB, nullable=False, server_default="[]"))


def downgrade():
    op.drop_column("arena_leagues", "openings")
