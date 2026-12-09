"""Clean up deprecated signup columns and add schema guards.

Revision ID: 20260428_0022
Revises: 20260410_0021
Create Date: 2026-04-28

"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20260428_0022"
down_revision: Union[str, None] = "20260410_0021"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.drop_column("users", "signup_email_verify_attempts")
    op.drop_column("users", "signup_email_code_expires_at")
    op.drop_column("users", "signup_email_code_hash")
    op.drop_column("users", "email_verified_at")

    op.execute(
        """
        ALTER TABLE users
        ADD CONSTRAINT ck_users_role
        CHECK (role IN ('user', 'moderator', 'admin')) NOT VALID
        """
    )
    op.execute(
        """
        ALTER TABLE posts
        ADD CONSTRAINT ck_posts_board_category
        CHECK (board_category IS NULL OR board_category IN ('notice', 'free', 'patch')) NOT VALID
        """
    )
    op.execute(
        """
        ALTER TABLE reports
        ADD CONSTRAINT ck_reports_status
        CHECK (status IN ('open', 'auto_closed', 'resolved')) NOT VALID
        """
    )
    op.execute(
        """
        ALTER TABLE reports
        ADD CONSTRAINT ck_reports_single_target
        CHECK ((post_id IS NULL) <> (comment_id IS NULL)) NOT VALID
        """
    )

    op.create_index(
        "ix_posts_visible_category_created",
        "posts",
        ["board_category", sa.text("created_at DESC"), sa.text("id DESC")],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL AND is_hidden = false"),
    )
    op.create_index(
        "ix_comments_visible_post_created",
        "comments",
        ["post_id", "created_at", "id"],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL AND is_hidden = false"),
    )
    op.create_index(
        "ix_comments_active_author_created",
        "comments",
        ["author_id", sa.text("created_at DESC"), sa.text("id DESC")],
        unique=False,
        postgresql_where=sa.text("deleted_at IS NULL"),
    )
    op.create_index(
        "ix_reports_open_post",
        "reports",
        ["post_id", "reporter_id"],
        unique=False,
        postgresql_where=sa.text("post_id IS NOT NULL AND status = 'open'"),
    )
    op.create_index(
        "ix_reports_open_comment",
        "reports",
        ["comment_id", "reporter_id"],
        unique=False,
        postgresql_where=sa.text("comment_id IS NOT NULL AND status = 'open'"),
    )


def downgrade() -> None:
    op.drop_index("ix_reports_open_comment", table_name="reports")
    op.drop_index("ix_reports_open_post", table_name="reports")
    op.drop_index("ix_comments_active_author_created", table_name="comments")
    op.drop_index("ix_comments_visible_post_created", table_name="comments")
    op.drop_index("ix_posts_visible_category_created", table_name="posts")

    op.drop_constraint("ck_reports_single_target", "reports", type_="check")
    op.drop_constraint("ck_reports_status", "reports", type_="check")
    op.drop_constraint("ck_posts_board_category", "posts", type_="check")
    op.drop_constraint("ck_users_role", "users", type_="check")

    op.add_column(
        "users",
        sa.Column("email_verified_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column("signup_email_code_hash", sa.String(length=64), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column("signup_email_code_expires_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "users",
        sa.Column(
            "signup_email_verify_attempts",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.alter_column("users", "signup_email_verify_attempts", server_default=None)
