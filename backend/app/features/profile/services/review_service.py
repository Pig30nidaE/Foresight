"""Owner-scoped history, long-lived awards and the linked-player report."""
import asyncio
from datetime import datetime, timedelta, timezone
from urllib.parse import urlencode
from uuid import UUID

from sqlalchemy import ARRAY, Text, and_, cast, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.forum import BrilliantCard, SavedAnalyzedGame, User
from app.db.session import AsyncSessionLocal
from app.features.profile.services.pagination import activity_page
from app.features.profile.services.review_metrics import REPORT_DAYS, analysis_report, review_metrics
from app.features.profile.services.review_proof import ReviewSource
from app.models.forum_schemas import ReviewIndexRequest
from app.models.profile_reviews import AnalysisReport, BrilliantCardList
from app.models.schemas import Platform

HISTORY_RETENTION = timedelta(days=365)


async def purge_expired_games(db: AsyncSession, *, owner: UUID | None = None) -> int:
    game = SavedAnalyzedGame
    expired = game.expires_at <= datetime.now(timezone.utc)
    if owner is not None:
        # Writes hold this user's row lock and must reclaim an expired unique key.
        condition = expired & (game.user_id == owner)
    else:
        # Opportunistic cleanup must not block an unrelated reader on a busy row.
        candidates = select(game.id).where(expired).with_for_update(skip_locked=True)
        condition = game.id.in_(candidates)
    result = await db.execute(delete(game).where(condition).execution_options(synchronize_session=False))
    return int(result.rowcount or 0)


async def persist_review(
    *, user: User, platform: Platform, source: ReviewSource, proof: str,
    pgn: str, final: dict, moves: list[dict], saved_game_id: UUID | None = None,
) -> bool:
    # Compute against the authenticated snapshot without holding a connection
    # or blocking account edits while parsing the game and building puzzles.
    user_id = user.id
    link = User.chesscom_username if platform == Platform.chessdotcom else User.lichess_username
    username = getattr(user, link.key)
    summary, report, cards = await asyncio.to_thread(review_metrics, source, username, pgn, final, moves)

    async with AsyncSessionLocal.begin() as db:
        account = (await db.execute(select(link).where(User.id == user_id).with_for_update())).one_or_none()
        if account is None:
            return False
        # A long-running review can outlive a link change. Only a different
        # playing side (including unlinking) changes the computed awards.
        current, = account
        if source.color_for(current) != source.color_for(username):
            summary, report, cards = await asyncio.to_thread(review_metrics, source, current, pgn, final, moves)
        summary["review_proof"] = proof
        game_id = final["game_id"]
        now = datetime.now(timezone.utc)
        dashboard = urlencode({
            "platform": platform.value, "username": summary["player"], "timeClass": source.time_class,
            "focusGameId": game_id,
        })
        label = f"{source.white} vs {source.black}"
        if source.played_at:
            label = f"{source.played_at.date()} · {label}"
        await purge_expired_games(db, owner=user_id)
        data = {
            "label": label, "dashboard_href": f"/dashboard?{dashboard}", "played_at": source.played_at,
            "analyzed_at": now, "expires_at": now + HISTORY_RETENTION,
            "summary": summary, "report": report, "pgn": pgn,
        }
        identity = dict(user_id=user_id, platform=platform.value, game_id=game_id, depth=final["depth"])
        if saved_game_id is not None:
            # A replay can finish after deletion or after a new review took the
            # same provider key. Only update the exact row the reader opened.
            updated = await db.scalar(
                update(SavedAnalyzedGame).filter_by(id=saved_game_id, pgn=pgn, **identity)
                .values(**data).returning(SavedAnalyzedGame.id)
            )
            if updated is None:
                return False
        else:
            history = insert(SavedAnalyzedGame).values(**identity, **data)
            await db.execute(history.on_conflict_do_update(
                constraint="uq_saved_analyzed_games_user_platform_game_depth",
                set_={key: history.excluded[key] for key in data},
            ))
        if cards:
            # The unique key intentionally omits depth, player perspective and review id.
            await db.execute(insert(BrilliantCard).values([
                {"user_id": user_id, "platform": platform.value, "game_id": game_id, **card}
                for card in cards
            ]).on_conflict_do_nothing(constraint="uq_brilliant_cards_move"))
        return True


async def collection_count(db: AsyncSession, user_id: UUID) -> int:
    return await db.scalar(select(func.count()).select_from(BrilliantCard).where(BrilliantCard.user_id == user_id))


async def list_cards(db: AsyncSession, user_id: UUID, page: int, page_size: int) -> BrilliantCardList:
    card = BrilliantCard
    stmt = (
        select(card.id, card.ply, card.move_number, card.color, card.san, card.uci,
               card.fen_before, card.fen_after, card.opening, card.collected_at)
        .where(card.user_id == user_id)
        .order_by(card.collected_at.desc(), card.ply.desc(), card.id.desc())
    )
    rows, total = await activity_page(db, stmt, page, page_size)
    return BrilliantCardList(items=rows, total=total)


def list_summary():
    # Only a full review needs its signed proof and per-move details.
    detail = cast(["review_proof", "tier_counts", "opponent_accuracy", "highlight_ply"], ARRAY(Text))
    return SavedAnalyzedGame.summary.op("-")(detail).label("summary")


async def review_index(db: AsyncSession, user_id: UUID, request: ReviewIndexRequest):
    """Match the history list's newest review per game without sending its private details."""
    game = SavedAnalyzedGame
    # Bookmarks predating the platform column only have a participant label.
    legacy = and_(game.platform == "", game.label.icontains(request.username, autoescape=True))
    stmt = (
        select(game.game_id, game.summary["color"].astext.label("color"),
               game.summary["accuracy"].astext.label("accuracy"))
        .where(game.user_id == user_id, game.expires_at > datetime.now(timezone.utc),
               game.game_id.in_(request.game_ids), or_(game.platform == request.platform.value, legacy))
        .distinct(game.game_id)
        .order_by(game.game_id, game.analyzed_at.desc(), game.id.desc())
    )
    return (await db.execute(stmt)).mappings().all()


async def get_report(db: AsyncSession, me: User, platform: Platform | None) -> AnalysisReport:
    game = SavedAnalyzedGame
    links = []
    for provider, name in ((Platform.chessdotcom, me.chesscom_username), (Platform.lichess, me.lichess_username)):
        if name and platform in (None, provider):
            links.append(and_(game.platform == provider.value, func.lower(game.summary["player"].astext) == name.lower()))
    if not links:
        return analysis_report([], platform)
    now = datetime.now(timezone.utc)
    # Across depths, prefer the deepest completed analysis, not the most recent rerun.
    unique_games = (
        select(game.id, game.platform, game.game_id, game.played_at, list_summary(), game.report)
        .where(game.user_id == me.id, game.report.is_not(None), game.expires_at > now,
               game.played_at.between(now - timedelta(days=REPORT_DAYS), now), or_(*links))
        .distinct(game.platform, game.game_id)
        .order_by(game.platform, game.game_id, game.depth.desc())
        .subquery()
    )
    rows = await db.execute(select(unique_games).order_by(unique_games.c.played_at.desc(), unique_games.c.id.desc()))
    return analysis_report(rows, platform)
