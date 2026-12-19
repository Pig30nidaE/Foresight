"""Index sign-in and consent email checks without changing account uniqueness."""

from alembic import op
import sqlalchemy as sa

revision = "20261219_email_lookup"
down_revision = "20261219_community"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_index(
        "ix_users_email_lower", "users", [sa.text("lower(email)")],
        postgresql_where=sa.text("email IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("ix_users_email_lower", table_name="users")
