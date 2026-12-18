import secrets
from datetime import datetime
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import delete, func, literal, or_, select, true
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.forum import Post, SavedArticle, User
from app.features.community.domain.board_annotations import validate_board_annotations_payload
from app.features.community.domain.chess import thumbnail_fen_for_post, validate_fen_optional, validate_pgn_optional
from app.features.community.services.paper_summary import paper_summary
from app.models.forum_schemas import ArticleDraft, SavedArticleList, SavedArticleOut


async def list_saved(
    db: AsyncSession, me: User, *, page: int = 1, page_size: int = 4, kind: str | None = None, q: str = "",
) -> SavedArticleList:
    # Count only visible bookmarks, then fetch manuscript data for just the selected page.
    title = func.coalesce(Post.title, SavedArticle.draft["title"].as_string())
    paper = func.coalesce(Post.paper, SavedArticle.draft["paper"])
    matches = (
        select(SavedArticle.id, SavedArticle.updated_at, SavedArticle.post_id)
        .outerjoin(Post, SavedArticle.post_id == Post.id)
        .where(
            SavedArticle.user_id == me.id,
            or_(
                SavedArticle.post_id.is_(None),
                Post.is_hidden.is_(False) & Post.deleted_at.is_(None) & Post.board_category.is_(None),
            ),
        )
    )
    if search := q.strip():
        matches = matches.where(or_(
            title.icontains(search, autoescape=True),
            paper["opening"].as_string().icontains(search, autoescape=True),
        ))
    visible = matches.cte()
    counts = select(
        func.count().filter(visible.c.post_id.is_(None)).label("drafts"),
        func.count(visible.c.post_id).label("bookmarks"),
    ).subquery()
    rows = select(visible)
    if kind:
        rows = rows.where(visible.c.post_id.is_(None) if kind == "draft" else visible.c.post_id.is_not(None))
    batch = (rows.order_by(visible.c.updated_at.desc(), visible.c.id.desc())
             .offset((page - 1) * page_size).limit(page_size).subquery())
    # Start with the counts so an empty slice still reports the true totals.
    stmt = (
        select(
            counts, batch.c.id, batch.c.updated_at, Post.public_id, title.label("title"), paper_summary(paper),
            *(func.coalesce(getattr(Post, field), SavedArticle.draft[field].as_string()).label(field)
              for field in ("fen_initial", "pgn_text", "thumbnail_image_url")),
        )
        .select_from(counts.outerjoin(batch, true()))
        .outerjoin(SavedArticle, SavedArticle.id == batch.c.id)
        .outerjoin(Post, Post.id == batch.c.post_id)
        .order_by(batch.c.updated_at.desc(), batch.c.id.desc())
    )
    result = (await db.execute(stmt)).all()
    drafts, bookmarks = result[0].drafts, result[0].bookmarks
    total = drafts if kind == "draft" else bookmarks if kind == "bookmark" else drafts + bookmarks
    items = [
        SavedArticleOut(
            id=row.id, updated_at=row.updated_at, kind="bookmark" if row.public_id else "draft",
            post_public_id=row.public_id, title=row.title, fen_initial=row.fen_initial,
            thumbnail_image_url=row.thumbnail_image_url, paper=row.paper,
            thumbnail_fen=thumbnail_fen_for_post(
                row.pgn_text, row.fen_initial, (row.paper or {}).get("ply"), published=bool(row.public_id),
            ),
        )
        for row in result if row.id is not None
    ]
    return SavedArticleList(items=items, total=total, drafts=drafts, bookmarks=bookmarks)


async def bookmark(db: AsyncSession, me: User, post_id: UUID) -> dict:
    visible = select(literal(me.id), Post.id).where(
        Post.id == post_id, Post.is_hidden.is_(False), Post.deleted_at.is_(None), Post.board_category.is_(None),
    ).with_for_update(read=True)
    stmt = insert(SavedArticle).from_select(["user_id", "post_id"], visible).on_conflict_do_update(
        constraint="uq_saved_article_bookmark", set_={"updated_at": func.now()},
    ).returning(SavedArticle.id)
    saved_id = await db.scalar(stmt)
    if saved_id is None:
        raise HTTPException(status_code=404, detail="Article not found")
    await db.commit()
    return {"id": saved_id}


async def owned_draft(
    db: AsyncSession, me: User, draft_id: UUID, *, lock: bool = False, expected: datetime | None = None,
) -> SavedArticle:
    stmt = select(SavedArticle).where(
        SavedArticle.id == draft_id, SavedArticle.user_id == me.id, SavedArticle.post_id.is_(None),
    )
    if lock:
        stmt = stmt.with_for_update().execution_options(populate_existing=True)
    item = await db.scalar(stmt)
    if item is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    # Compare after acquiring the row lock, including share/revoke operations.
    if expected is not None and item.updated_at != expected:
        raise HTTPException(status_code=409, detail="Draft has changed. Open the latest version.")
    return item


async def _commit_revision(db: AsyncSession, item: SavedArticle) -> dict:
    await db.flush()
    result = {"id": item.id, "share_token": item.share_token, "updated_at": item.updated_at}
    await db.commit()
    return result


async def save_draft(
    db: AsyncSession, me: User, draft_id: UUID | None, body: ArticleDraft, expected: datetime | None = None,
) -> dict:
    try:
        validate_pgn_optional(body.pgn_text)
        validate_fen_optional(body.fen_initial)
        body.board_annotations = validate_board_annotations_payload(body.board_annotations)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    content = body.model_dump()
    if draft_id is None:
        item = SavedArticle(user_id=me.id)
        db.add(item)
    else:
        item = await owned_draft(db, me, draft_id, lock=True, expected=expected)
        # An edit stays private unless the author explicitly shares this revision.
        if item.draft != content:
            item.share_token = None
    item.draft = content
    return await _commit_revision(db, item)


async def share_draft(
    db: AsyncSession, me: User, draft_id: UUID, enabled: bool, expected: datetime | None = None,
) -> dict:
    item = await owned_draft(db, me, draft_id, lock=True, expected=expected)
    item.share_token = (item.share_token or secrets.token_urlsafe(32)) if enabled else None
    return await _commit_revision(db, item)


async def shared_draft(db: AsyncSession, token: str) -> dict:
    row = (await db.execute(
        select(SavedArticle.draft, User.display_name).join(User, User.id == SavedArticle.user_id)
        .where(SavedArticle.share_token == token, SavedArticle.post_id.is_(None))
    )).one_or_none()
    if row is None:
        raise HTTPException(status_code=404, detail="Draft not found")
    return {"draft": row.draft, "author": row.display_name}


async def remove(db: AsyncSession, me: User, item_id: UUID, expected: datetime | None = None) -> None:
    if expected is not None:
        await db.delete(await owned_draft(db, me, item_id, lock=True, expected=expected))
    else:
        stmt = delete(SavedArticle).where(SavedArticle.id == item_id, SavedArticle.user_id == me.id)
        if await db.scalar(stmt.returning(SavedArticle.id)) is None:
            raise HTTPException(status_code=404, detail="Saved article not found")
    await db.commit()
