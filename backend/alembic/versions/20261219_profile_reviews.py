"""Private provider-backed game reviews, profile appearance and Brilliant collection."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql as pg

revision = "20261219_profile_reviews"
down_revision = "20261215_arena_low_effort"
branch_labels = None
depends_on = None

_HISTORY = "saved_analyzed_games"
_OLD_KEY = "uq_saved_analyzed_games_user_game_depth"
_REVIEW_KEY = "uq_saved_analyzed_games_user_platform_game_depth"


def upgrade() -> None:
    op.add_column("users", sa.Column("country_code", sa.String(2)))
    op.add_column("users", sa.Column("chesscom_username", sa.String(25)))
    op.add_column("users", sa.Column("lichess_username", sa.String(30)))
    op.add_column("users", sa.Column("collection_public", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("users", sa.Column("customization", pg.JSONB(), nullable=False, server_default="{}"))

    op.add_column(_HISTORY, sa.Column("platform", sa.String(12), nullable=False, server_default=""))
    op.add_column(_HISTORY, sa.Column("played_at", sa.DateTime(timezone=True)))
    op.add_column(_HISTORY, sa.Column("summary", pg.JSONB()))
    op.add_column(_HISTORY, sa.Column("report", pg.JSONB()))
    op.add_column(_HISTORY, sa.Column("pgn", sa.Text()))
    # Old links identify the provider, but cannot attest to grades or player ownership.
    op.execute("""
        UPDATE saved_analyzed_games
           SET platform = substring(dashboard_href from '[?&]platform=(chess[.]com|lichess)(&|$)')
         WHERE dashboard_href ~ '[?&]platform=(chess[.]com|lichess)(&|$)'
    """)
    op.drop_constraint(_OLD_KEY, _HISTORY, type_="unique")
    op.create_unique_constraint(_REVIEW_KEY, _HISTORY, ["user_id", "platform", "game_id", "depth"])
    op.execute("ALTER TABLE saved_analyzed_games ENABLE ROW LEVEL SECURITY")

    op.create_table(
        "brilliant_cards",
        sa.Column("id", pg.UUID(as_uuid=True), primary_key=True),
        sa.Column("user_id", pg.UUID(as_uuid=True), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("platform", sa.String(12), nullable=False),
        sa.Column("game_id", sa.String(120), nullable=False),
        sa.Column("ply", sa.Integer(), nullable=False),
        sa.Column("move_number", sa.Integer(), nullable=False),
        sa.Column("color", sa.String(5), nullable=False),
        sa.Column("san", sa.String(16), nullable=False),
        sa.Column("uci", sa.String(5), nullable=False),
        sa.Column("fen_before", sa.Text(), nullable=False),
        sa.Column("fen_after", sa.Text(), nullable=False),
        sa.Column("opening", sa.Text()),
        sa.Column("collected_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("user_id", "platform", "game_id", "ply", name="uq_brilliant_cards_move"),
    )
    op.create_index("ix_brilliant_cards_user_collected", "brilliant_cards", ["user_id", "collected_at", "ply"])
    op.execute("ALTER TABLE brilliant_cards ENABLE ROW LEVEL SECURITY")


def downgrade() -> None:
    op.drop_table("brilliant_cards")
    op.drop_constraint(_REVIEW_KEY, _HISTORY, type_="unique")
    # Preserve separate bookmarks even if two providers used the same id.
    op.execute("""
        WITH ranked AS (
            SELECT id, row_number() OVER (PARTITION BY user_id, game_id, depth ORDER BY analyzed_at DESC, id) AS rn
              FROM saved_analyzed_games
        )
        UPDATE saved_analyzed_games AS g SET game_id = g.id::text
          FROM ranked WHERE ranked.id = g.id AND ranked.rn > 1
    """)
    op.create_unique_constraint(_OLD_KEY, _HISTORY, ["user_id", "game_id", "depth"])
    for field in ("platform", "played_at", "summary", "report", "pgn"):
        op.drop_column(_HISTORY, field)
    for field in ("country_code", "chesscom_username", "lichess_username", "collection_public", "customization"):
        op.drop_column("users", field)
