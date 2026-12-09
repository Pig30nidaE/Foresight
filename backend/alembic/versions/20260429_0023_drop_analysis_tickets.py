"""Remove obsolete analysis ticket columns.

Revision ID: 20260429_0023
Revises: 20260428_0022
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20260429_0023"
down_revision: Union[str, None] = "20260428_0022"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_column("users", "last_ticket_earned_at")
    op.drop_column("users", "analysis_tickets")


def downgrade() -> None:
    op.add_column(
        "users", sa.Column("analysis_tickets", sa.Integer(), nullable=False, server_default="5")
    )
    op.add_column(
        "users", sa.Column("last_ticket_earned_at", sa.DateTime(timezone=True), nullable=True)
    )
