"""Discussion questions, paper metadata and private manuscripts."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261219_community"
down_revision = "20261219_lab_studies"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.drop_constraint("ck_posts_board_category", "posts", type_="check")
    op.create_check_constraint(
        "ck_posts_board_category", "posts",
        "board_category IS NULL OR board_category IN ('notice', 'free', 'patch', 'question')",
    )
    op.add_column("posts", sa.Column("paper", postgresql.JSONB(), nullable=True))
    op.add_column("posts", sa.Column("accepted_comment_id", postgresql.UUID(), nullable=True))
    op.create_table(
        "saved_articles",
        sa.Column("id", postgresql.UUID(), primary_key=True),
        sa.Column("user_id", postgresql.UUID(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("post_id", postgresql.UUID(), sa.ForeignKey("posts.id", ondelete="CASCADE")),
        sa.Column("draft", postgresql.JSONB()),
        sa.Column("share_token", sa.String(48), unique=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("user_id", "post_id", name="uq_saved_article_bookmark"),
        sa.CheckConstraint("(post_id IS NULL) <> (draft IS NULL)", name="ck_saved_article_kind"),
    )
    op.create_index("ix_saved_articles_user_time", "saved_articles", ["user_id", "updated_at"])
    op.execute("ALTER TABLE saved_articles ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("saved_articles")
    op.drop_column("posts", "accepted_comment_id")
    op.drop_column("posts", "paper")
    op.execute("UPDATE posts SET board_category = 'free' WHERE board_category = 'question'")
    op.drop_constraint("ck_posts_board_category", "posts", type_="check")
    op.create_check_constraint(
        "ck_posts_board_category", "posts",
        "board_category IS NULL OR board_category IN ('notice', 'free', 'patch')",
    )
