import base64
import json
import uuid
from datetime import datetime

from fastapi import HTTPException, status
from sqlalchemy import func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import contains_eager, defer, selectinload

from app.db.models.forum import Comment, Post, PostLike, SavedArticle, User
from app.models.forum_schemas import AuthorOut, CommentOut, PostDetail, PostListItem, PostListResponse
from app.features.community.domain.chess import thumbnail_fen_for_post
from app.features.community.services.paper_summary import paper_summary
from app.shared.public_ids import try_parse_uuid

_PREVIEW_LEN = 280
MAX_RANKED_PAGE = 500
_AUTHOR_FIELDS = (User.id, User.public_id, User.display_name, User.avatar_url, User.role)


def _encode_cursor(created_at: datetime, post_id: uuid.UUID) -> str:
    payload = json.dumps({"t": created_at.isoformat(), "i": str(post_id)})
    return base64.urlsafe_b64encode(payload.encode()).decode().rstrip("=")


def _decode_cursor(raw: str) -> tuple[datetime, uuid.UUID]:
    try:
        if len(raw) > 256:
            raise ValueError
        pad = "=" * (-len(raw) % 4)
        data = json.loads(base64.b64decode(raw + pad, altchars=b"-_", validate=True).decode())
        if not isinstance(data, dict) or not isinstance(data.get("t"), str) or not isinstance(data.get("i"), str):
            raise ValueError
        timestamp = datetime.fromisoformat(data["t"])
        if timestamp.tzinfo is None:
            raise ValueError
        return timestamp, uuid.UUID(data["i"])
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid cursor",
        ) from exc


ANONYMOUS_AUTHOR = AuthorOut(
    id=None,
    public_id="anonymous",
    display_name="익명",
    avatar_url=None,
    role="guest",
)


def _author_out(user: User | None) -> AuthorOut:
    if user is None:
        return ANONYMOUS_AUTHOR
    return AuthorOut(
        id=user.id,
        public_id=user.public_id,
        display_name=user.display_name,
        avatar_url=user.avatar_url,
        role=user.role,
    )


def _comment_visible_for_detail(c: Comment) -> bool:
    return c.deleted_at is None and not c.is_hidden


def _ordered_threaded_comments(comments: list[Comment]) -> list[Comment]:
    roots: list[Comment] = []
    replies: dict[uuid.UUID, list[Comment]] = {}
    for comment in comments:
        if not _comment_visible_for_detail(comment):
            continue
        parent_id = comment.parent_comment_id
        if parent_id is None:
            roots.append(comment)
        else:
            replies.setdefault(parent_id, []).append(comment)

    ordered: list[Comment] = []
    roots.sort(key=lambda c: c.created_at)
    for root in roots:
        ordered.append(root)
        if children := replies.pop(root.id, None):
            children.sort(key=lambda c: c.created_at)
            ordered.extend(children)
    # Keep visible replies to removed parents in their original order.
    if replies:
        ordered.extend(c for c in comments if c.parent_comment_id in replies and _comment_visible_for_detail(c))
    return ordered


def _is_admin_user(user: User) -> bool:
    return (user.role or "").strip().lower() == "admin"


def _can_moderate_all_content(user: User) -> bool:
    r = (user.role or "").strip().lower()
    return r in ("admin", "moderator")


def _can_edit_post(me: User, post: Post) -> bool:
    if post.board_category in ("notice", "patch"):
        return _is_admin_user(me)
    return post.author_id == me.id or _can_moderate_all_content(me)


async def _load_visible_post_by_route_key(db: AsyncSession, post_id: str) -> Post | None:
    pid_uuid = try_parse_uuid(post_id)
    stmt = (
        select(Post)
        .options(
            selectinload(Post.author).load_only(*_AUTHOR_FIELDS),
            selectinload(Post.comments.and_(Comment.deleted_at.is_(None), Comment.is_hidden.is_(False)))
            .selectinload(Comment.author).load_only(*_AUTHOR_FIELDS),
        )
        .where(Post.deleted_at.is_(None), Post.is_hidden.is_(False))
    )
    if pid_uuid is not None:
        stmt = stmt.where(Post.id == pid_uuid)
    else:
        stmt = stmt.where(Post.public_id == post_id)
    return (await db.execute(stmt)).scalar_one_or_none()


async def _list_posts_core(
    db: AsyncSession,
    me: User | None,
    *,
    forum_only: bool,
    board_kind: str | None,
    limit: int,
    cursor: str | None,
    sort: str,
    page: int,
    q: str | None,
    positions: bool,
    kind: str | None = None,
    topic: str | None = None,
    counts: bool = False,
) -> PostListResponse:
    c_count = select(func.count(Comment.id)).where(
        Comment.post_id == Post.id, Comment.deleted_at.is_(None), Comment.is_hidden.is_(False),
        or_(Post.board_category.is_distinct_from("question"), Comment.parent_comment_id.is_(None)),
    ).scalar_subquery()
    l_count = (
        select(func.count())
        .select_from(PostLike)
        .where(PostLike.post_id == Post.id)
        .scalar_subquery()
    )
    if me is not None:
        liked = (
            select(func.count())
            .select_from(PostLike)
            .where(PostLike.post_id == Post.id, PostLike.user_id == me.id)
            .scalar_subquery()
        )
    else:
        liked = select(literal(0)).scalar_subquery()

    where_clauses = [Post.deleted_at.is_(None), Post.is_hidden.is_(False)]
    if forum_only:
        where_clauses.append(Post.board_category.is_(None))
    elif board_kind is None:
        where_clauses.append(Post.board_category.is_not(None))
    else:
        where_clauses.append(Post.board_category == board_kind)
    if positions:
        where_clauses.append(or_(Post.fen_initial.is_not(None), Post.pgn_text.is_not(None)))

    q_norm = (q or "").strip()
    if q_norm:
        escaped = q_norm.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        where_clauses.append(
            or_(
                Post.title.ilike(pattern, escape="\\"),
                Post.body.ilike(pattern, escape="\\"),
                User.display_name.ilike(pattern, escape="\\"),
                Post.paper["opening"].as_string().ilike(pattern, escape="\\"),
                Post.paper["abstract"].as_string().ilike(pattern, escape="\\"),
            )
        )

    paper_kind = func.coalesce(Post.paper["kind"].as_string(), "research")
    paper_topic = Post.paper["topic"].as_string()
    facets = None
    if counts:
        # Counts describe all search matches, not just the visible page.
        aggregate = select(paper_kind, paper_topic, func.count(Post.id)).select_from(Post)
        if q_norm:
            aggregate = aggregate.outerjoin(User, Post.author_id == User.id)
        aggregate = aggregate.where(*where_clauses).group_by(paper_kind, paper_topic)
        facets = {"all": 0}
        for group, subject, count in await db.execute(aggregate):
            facets["all"] += count
            facets[group] = facets.get(group, 0) + count
            if subject:
                facets[subject] = facets.get(subject, 0) + count
    if kind:
        where_clauses.append(paper_kind == kind)
    if topic:
        where_clauses.append(paper_topic == topic)

    sort_key = (sort or "new").lower()
    if sort_key not in ("new", "old", "likes", "comments"):
        sort_key = "new"

    stmt = (
        select(Post, c_count, l_count, liked, func.left(Post.body, _PREVIEW_LEN + 1), paper_summary(Post.paper))
        .outerjoin(Post.author)
        .options(
            contains_eager(Post.author).load_only(*_AUTHOR_FIELDS),
            defer(Post.body, raiseload=True),
            defer(Post.paper, raiseload=True),
            defer(Post.board_annotations, raiseload=True),
        )
        .where(*where_clauses)
    )

    next_cursor: str | None = None
    next_page: int | None = None

    if sort_key in ("likes", "comments"):
        if sort_key == "likes":
            stmt = stmt.order_by(l_count.desc(), Post.created_at.desc(), Post.id.desc())
        else:
            stmt = stmt.order_by(c_count.desc(), Post.created_at.desc(), Post.id.desc())
        offset = max(0, (page - 1) * limit)
        stmt = stmt.offset(offset).limit(limit + 1)
        rows = (await db.execute(stmt)).all()
        has_more = len(rows) > limit
        rows = rows[:limit]
        if has_more and page < MAX_RANKED_PAGE:
            next_page = page + 1
    else:
        ascending = sort_key == "old"
        if ascending:
            stmt = stmt.order_by(Post.created_at.asc(), Post.id.asc())
        else:
            stmt = stmt.order_by(Post.created_at.desc(), Post.id.desc())
        stmt = stmt.limit(limit + 1)
        if cursor:
            t, i = _decode_cursor(cursor)
            if ascending:
                stmt = stmt.where((Post.created_at > t) | ((Post.created_at == t) & (Post.id > i)))
            else:
                stmt = stmt.where((Post.created_at < t) | ((Post.created_at == t) & (Post.id < i)))
        rows = (await db.execute(stmt)).all()
        has_more = len(rows) > limit
        rows = rows[:limit]
        if has_more and rows:
            last = rows[-1][0]
            next_cursor = _encode_cursor(last.created_at, last.id)

    items: list[PostListItem] = []
    for post, cc, lc, lm, preview, paper in rows:
        body_preview = preview if len(preview) <= _PREVIEW_LEN else preview[:_PREVIEW_LEN] + "…"
        pgn_stripped = (post.pgn_text or "").strip() or None
        items.append(
            PostListItem(
                id=post.id,
                public_id=post.public_id,
                title=post.title,
                body_preview=body_preview,
                created_at=post.created_at,
                updated_at=post.updated_at,
                board_category=post.board_category,
                paper=paper,
                author=_author_out(post.author),
                comment_count=int(cc),
                like_count=int(lc),
                liked_by_me=bool(lm),
                has_pgn=bool(pgn_stripped),
                has_fen=bool(post.fen_initial and post.fen_initial.strip()),
                thumbnail_fen=thumbnail_fen_for_post(post.pgn_text, post.fen_initial, (paper or {}).get("ply")),
                thumbnail_image_url=post.thumbnail_image_url,
                pgn_text=pgn_stripped,
            )
        )

    return PostListResponse(items=items, next_cursor=next_cursor, next_page=next_page, counts=facets)


async def list_forum_posts(
    *,
    db: AsyncSession,
    me: User | None,
    limit: int,
    cursor: str | None,
    sort: str,
    page: int,
    q: str | None,
    kind: str | None = None,
    topic: str | None = None,
    positions: bool = False,
    counts: bool = False,
) -> PostListResponse:
    return await _list_posts_core(
        db,
        me,
        forum_only=True,
        kind=kind,
        topic=topic,
        counts=counts,
        positions=positions,
        board_kind=None,
        limit=limit,
        cursor=cursor,
        sort=sort,
        page=page,
        q=q,
    )


async def list_board_posts(
    *,
    db: AsyncSession,
    me: User | None,
    kind: str | None,
    limit: int,
    cursor: str | None,
    sort: str,
    page: int,
    q: str | None,
    positions: bool = False,
) -> PostListResponse:
    return await _list_posts_core(
        db,
        me,
        forum_only=False,
        positions=positions,
        board_kind=kind,
        limit=limit,
        cursor=cursor,
        sort=sort,
        page=page,
        q=q,
    )


async def get_post_detail(*, db: AsyncSession, me: User | None, post_id: str) -> PostDetail:
    post = await _load_visible_post_by_route_key(db, post_id)
    if post is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Post not found")

    pid = post.id
    like_count = func.count(PostLike.user_id)
    mine = func.count().filter(PostLike.user_id == me.id) if me is not None else literal(0)
    bookmark = (
        select(SavedArticle.id).where(SavedArticle.post_id == pid, SavedArticle.user_id == me.id).scalar_subquery()
        if me is not None and post.board_category is None else literal(None)
    )
    lc, liked, bookmark_id = (await db.execute(
        select(like_count, mine, bookmark).where(PostLike.post_id == pid)
    )).one()

    comments_out = []
    for c in _ordered_threaded_comments(post.comments):
        can_c = me is not None and (c.author_id == me.id or _can_moderate_all_content(me))
        comments_out.append(
            CommentOut(
                id=c.id,
                body=c.body,
                created_at=c.created_at,
                parent_comment_id=c.parent_comment_id,
                author=_author_out(c.author),
                can_edit=can_c,
                revision=c.revision if can_c else None,
            )
        )

    return PostDetail(
        id=post.id,
        public_id=post.public_id,
        title=post.title,
        body=post.body,
        paper=post.paper,
        bookmark_id=bookmark_id,
        accepted_comment_id=next((c.id for c in comments_out if c.id == post.accepted_comment_id), None),
        pgn_text=post.pgn_text,
        fen_initial=post.fen_initial,
        board_annotations=post.board_annotations,
        board_category=post.board_category,
        thumbnail_image_url=post.thumbnail_image_url,
        created_at=post.created_at,
        updated_at=post.updated_at,
        author=_author_out(post.author),
        comment_count=(sum(c.parent_comment_id is None for c in comments_out)
                       if post.board_category == "question" else len(comments_out)),
        like_count=int(lc or 0),
        liked_by_me=bool(liked),
        comments=comments_out,
        can_edit=me is not None and _can_edit_post(me, post),
    )
