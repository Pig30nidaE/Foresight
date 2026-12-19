from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

from fastapi import HTTPException, Request, UploadFile, status
from sqlalchemy import Row, delete, func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer
from starlette.concurrency import run_in_threadpool

from app.db.models.forum import AccountDeletionSurvey, Comment, Post, SavedAnalyzedGame, User
from app.features.community.domain.chess import thumbnail_fen_for_post
from app.features.community.services.paper_summary import paper_summary
from app.features.profile.services import review_service
from app.features.profile.services.pagination import activity_page
from app.models.forum_schemas import (
    AccountWithdrawRequest,
    MeResponse,
    MyCommentListItem,
    MyCommentListResponse,
    MyPostListItem,
    MyPostListResponse,
    ProfileUpdateRequest,
    SavedAnalyzedGameCreateRequest,
    SavedAnalyzedGameDetail,
    SavedAnalyzedGameItem,
    SavedAnalyzedGameListResponse,
    SignupEmailCodeVerify,
    SignupRequest,
    UploadResponse,
    UserPublicProfileResponse,
)
from app.models.profile_reviews import BrilliantCardList, ProfileCustomization
from app.models.schemas import Platform
from app.shared.display_name import normalize_display_name
from app.shared.image_storage import upload_image_bytes
from app.shared.image_validation import IMAGE_BYTES, read_upload_bytes_with_limit, sanitize_upload_image_bytes
from app.shared.public_ids import try_parse_uuid
from app.shared.protected_admin import is_protected_admin_email, protected_admin_display_name
from app.shared.signup_helpers import (
    duplicate_email_message,
    has_email_conflict,
    lock_profile,
    mask_email_for_display,
    normalize_email,
    provider_identity,
)

_BUILTIN_AVATARS = frozenset({
    "/chess/knight.png", "/chess/pieces/wN.svg", "/chess/pieces/bQ.svg", "/chess/pieces/wR.svg",
})
_DISPLAY_NAME_CHANGE_COOLDOWN = timedelta(days=7)
_WITHDRAW_RECENT_AUTH_WINDOW = timedelta(minutes=5)


def _is_protected_account(user: User) -> bool:
    return is_protected_admin_email(user.email)


def _normalize_display_name(value: str) -> str:
    return normalize_display_name(value)


def _display_name_change_available_at(user: User) -> datetime | None:
    changed_at = user.display_name_changed_at
    if changed_at is None:
        return None
    return changed_at + _DISPLAY_NAME_CHANGE_COOLDOWN


async def _is_display_name_taken(db: AsyncSession, *, my_user_id, display_name: str) -> bool:
    name_key = display_name.strip().lower()
    taken = await db.scalar(
        select(func.count())
        .select_from(User)
        .where(
            User.id != my_user_id,
            func.lower(func.trim(User.display_name)) == name_key,
        )
    )
    return bool(taken)


def _validate_avatar_url_value(url: str) -> str:
    u = url.strip()
    if u in _BUILTIN_AVATARS:
        return u
    if len(u) > 2048:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Avatar URL too long")
    if not u.startswith(("https://", "http://")):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Avatar URL must start with http:// or https://",
        )
    return u


def _normalize_dashboard_href(value: str | None) -> str | None:
    if value is None:
        return None
    href = value.strip()
    if not href:
        return None
    if len(href) > 1024:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="dashboard_href too long")
    if href != "/dashboard" and not href.startswith("/dashboard?"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="dashboard_href must start with /dashboard",
        )
    return href


def _assert_recent_auth_for_withdrawal(claims: dict) -> None:
    # A refreshed bridge JWT has a new iat even if the OAuth session is old.
    auth_time = claims.get("auth_time")
    now = int(datetime.now(timezone.utc).timestamp())
    if type(auth_time) is not int or not 0 <= now - auth_time <= _WITHDRAW_RECENT_AUTH_WINDOW.total_seconds():
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "code": "RECENT_AUTH_REQUIRED",
                "message": "보안을 위해 다시 로그인한 뒤 탈퇴를 진행해 주세요.",
            },
        )


def _to_saved_analyzed_game_item(row: SavedAnalyzedGame | Row) -> SavedAnalyzedGameItem:
    return SavedAnalyzedGameItem(
        id=row.id,
        game_id=row.game_id,
        label=row.label,
        depth=row.depth,
        dashboard_href=row.dashboard_href,
        analyzed_at=row.analyzed_at,
        platform=row.platform or None,
        played_at=row.played_at,
        has_pgn=row.summary is not None,
        **(row.summary or {}),
    )


async def _me_response(db: AsyncSession, me: User, *, collection_count: int | None = None) -> MeResponse:
    norm = None if me.signup_completed else normalize_email(me.email)
    masked_conflict = mask_email_for_display(norm) if norm and await has_email_conflict(db, me.id, norm) else None
    needs_email_verification = False
    email_verified = True
    return MeResponse(
        id=me.id,
        public_id=me.public_id,
        email=me.email,
        display_name=me.display_name,
        avatar_url=me.avatar_url,
        role=me.role,
        signup_completed=me.signup_completed,
        profile_public=me.profile_public,
        country_code=me.country_code,
        chesscom_username=me.chesscom_username,
        lichess_username=me.lichess_username,
        collection_public=me.collection_public,
        collection_count=collection_count if collection_count is not None else await review_service.collection_count(db, me.id),
        customization=me.customization,
        display_name_changed_at=me.display_name_changed_at,
        display_name_change_available_at=_display_name_change_available_at(me),
        email_conflict=masked_conflict is not None,
        masked_conflict_email=masked_conflict,
        needs_email_verification=needs_email_verification,
        email_verified=email_verified,
    )


async def get_me_handler(*, me: User, db: AsyncSession) -> MeResponse:
    return await _me_response(db, me)


async def request_signup_email_code_handler(
    *,
    request: Request,
    db: AsyncSession,
    me: User,
):
    _ = (request, db, me)
    raise HTTPException(
        status_code=status.HTTP_410_GONE,
        detail="이메일 2차 인증 기능은 폐기되었습니다. OAuth 로그인 후 바로 회원가입을 진행해 주세요.",
    )


async def verify_signup_email_code_handler(
    *,
    request: Request,
    payload: SignupEmailCodeVerify,
    db: AsyncSession,
    me: User,
):
    _ = (request, payload, db, me)
    raise HTTPException(
        status_code=status.HTTP_410_GONE,
        detail="이메일 2차 인증 기능은 폐기되었습니다. OAuth 로그인 후 바로 회원가입을 진행해 주세요.",
    )


async def complete_signup_handler(
    *,
    request: Request,
    payload: SignupRequest,
    db: AsyncSession,
    me: User,
) -> MeResponse:
    _ = request
    if not payload.agree_terms:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Terms agreement required")
    me = await lock_profile(db, me)
    if me.signup_completed:
        # Losing the first response must not turn signup into a profile update.
        return await _me_response(db, me)
    norm = normalize_email(me.email)
    if norm and await has_email_conflict(db, me.id, norm):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=duplicate_email_message(mask_email_for_display(norm)),
        )

    if _is_protected_account(me):
        me.display_name = protected_admin_display_name()
        me.role = "admin"
    else:
        normalized_name = _normalize_display_name(payload.display_name)
        if await _is_display_name_taken(db, my_user_id=me.id, display_name=normalized_name):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="이미 사용 중인 닉네임입니다.",
            )
        me.display_name = normalized_name

    me.terms_accepted_at = datetime.now(timezone.utc)
    me.avatar_sync_oauth = False
    me.avatar_url = None
    me.signup_completed = True
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="이미 사용 중인 닉네임입니다.",
        ) from exc

    await db.refresh(me)
    return await _me_response(db, me)


async def update_my_profile_handler(
    *,
    request: Request,
    payload: ProfileUpdateRequest,
    claims: dict,
    db: AsyncSession,
    me: User,
) -> MeResponse:
    _ = request
    data = payload.model_dump(exclude_unset=True)
    if not data:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No profile fields provided")

    if data.get("restore_oauth_avatar") and (
        data.get("use_site_default_avatar") is True or "avatar_url" in data
    ):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Conflicting avatar options",
        )
    if data.get("use_site_default_avatar") is True and "avatar_url" in data:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Conflicting avatar options",
        )

    me = await lock_profile(db, me)
    changed = False

    if data.get("restore_oauth_avatar") is True:
        me.avatar_sync_oauth = True
        pic = claims.get("picture")
        me.avatar_url = str(pic).strip() if pic else None
        changed = True
    elif data.get("use_site_default_avatar") is True:
        me.avatar_sync_oauth = False
        me.avatar_url = None
        changed = True
    elif "avatar_url" in data:
        raw = data["avatar_url"]
        if raw is None or (isinstance(raw, str) and not str(raw).strip()):
            me.avatar_sync_oauth = False
            me.avatar_url = None
            changed = True
        else:
            validated_url = _validate_avatar_url_value(str(raw))
            me.avatar_url = validated_url
            me.avatar_sync_oauth = False
            changed = True

    if _is_protected_account(me):
        protected_name = protected_admin_display_name()
        if me.display_name != protected_name:
            me.display_name = protected_name
            changed = True
        if (me.role or "").strip().lower() != "admin":
            me.role = "admin"
            changed = True
    elif "display_name" in data and data["display_name"] is not None:
        new_name = _normalize_display_name(data["display_name"])
        if new_name != me.display_name.strip():
            now = datetime.now(timezone.utc)
            available_at = _display_name_change_available_at(me)
            if available_at is not None and now < available_at:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail=(
                        "닉네임은 7일에 한 번만 변경할 수 있습니다. "
                        f"다음 변경 가능 시각: {available_at.isoformat()}"
                    ),
                )
            if await _is_display_name_taken(db, my_user_id=me.id, display_name=new_name):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="이미 사용 중인 닉네임입니다.",
                )
            me.display_name = new_name
            me.display_name_changed_at = now
            changed = True

    collection_count = None
    if payload.customization is not None:
        selection = ProfileCustomization.model_validate({**me.customization, **data["customization"]})
        if required := selection.required_cards:
            collection_count = await review_service.collection_count(db, me.id)
            if collection_count < required:
                raise HTTPException(status_code=403, detail="Profile item is not unlocked")
        data["customization"] = selection.model_dump()

    required_fields = ("profile_public", "collection_public", "customization")
    for key in (*required_fields, "country_code", "chesscom_username", "lichess_username"):
        if key not in data or (data[key] is None and key in required_fields):
            continue
        if data[key] != getattr(me, key):
            setattr(me, key, data[key])
            changed = True

    if changed:
        try:
            await db.commit()
        except IntegrityError as exc:
            await db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="이미 사용 중인 닉네임입니다.",
            ) from exc

    # lock_profile refreshed the row and sessions retain it through commit.
    # Return this edit's values, not a later writer's settings.
    return await _me_response(db, me, collection_count=collection_count)


async def withdraw_my_account_handler(
    *,
    payload: AccountWithdrawRequest,
    claims: dict,
    db: AsyncSession,
) -> None:
    _assert_recent_auth_for_withdrawal(claims)
    provider, account_id = provider_identity(claims)
    # Never bootstrap an account on withdrawal. Only the request that deleted
    # the row may save a survey; the database cascades the dependent content.
    removed = await db.scalar(delete(User).where(
        User.provider == provider, User.provider_account_id == account_id,
    ).returning(User.id))
    if removed is None:
        return
    feedback = payload.additional_feedback.strip() if payload.additional_feedback else None
    db.add(
        AccountDeletionSurvey(
            reason_code=payload.reason_code,
            additional_feedback=feedback or None,
        )
    )
    await db.commit()


async def save_analyzed_game_handler(
    *,
    request: Request,
    payload: SavedAnalyzedGameCreateRequest,
    db: AsyncSession,
    me: User,
) -> SavedAnalyzedGameItem:
    _ = request
    game_id = payload.game_id.strip()
    label = payload.label.strip()
    if not game_id:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="game_id is required")
    if not label:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="label is required")

    now = datetime.now(timezone.utc)
    expires_at = now + review_service.HISTORY_RETENTION
    dashboard_href = _normalize_dashboard_href(payload.dashboard_href)
    params = parse_qs(urlsplit(dashboard_href or "").query)
    platform = params.get("platform", [""])[0]
    if platform not in (Platform.chessdotcom.value, Platform.lichess.value):
        platform = ""

    # Serialize the compatibility read/update with engine-backed review writes.
    # Otherwise a bookmark can overwrite review metadata after the review upsert.
    await db.execute(select(User.id).where(User.id == me.id).with_for_update())
    await review_service.purge_expired_games(db, owner=me.id)

    existing = (
        (
            await db.execute(
                select(SavedAnalyzedGame).where(
                    SavedAnalyzedGame.user_id == me.id,
                    SavedAnalyzedGame.platform == platform,
                    SavedAnalyzedGame.game_id == game_id,
                    SavedAnalyzedGame.depth == payload.depth,
                )
            )
        )
        .scalars()
        .first()
    )

    if existing is None:
        row = SavedAnalyzedGame(
            user_id=me.id,
            platform=platform,
            game_id=game_id,
            label=label,
            depth=payload.depth,
            dashboard_href=dashboard_href,
            analyzed_at=now,
            expires_at=expires_at,
        )
        db.add(row)
    elif existing.summary is not None:
        # Compatibility bookmarks cannot modify or extend an engine-backed review.
        return _to_saved_analyzed_game_item(existing)
    else:
        existing.label = label
        existing.dashboard_href = dashboard_href
        existing.analyzed_at = now
        existing.expires_at = expires_at
        row = existing

    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="이미 저장된 분석 게임입니다.",
        ) from exc

    await db.refresh(row)
    return _to_saved_analyzed_game_item(row)


async def get_my_analyzed_games_handler(
    *,
    db: AsyncSession,
    me: User,
    page: int,
    page_size: int,
    q: str | None,
    depth: int | None,
) -> SavedAnalyzedGameListResponse:
    if page == 1 and await review_service.purge_expired_games(db):
        await db.commit()

    now = datetime.now(timezone.utc)
    where_clause = [
        SavedAnalyzedGame.user_id == me.id,
        SavedAnalyzedGame.expires_at > now,
    ]
    if depth is not None:
        where_clause.append(SavedAnalyzedGame.depth == depth)

    search = (q or "").strip()
    if search:
        tokens = [token for token in search.split() if token]
        for token in tokens:
            where_clause.append(
                or_(
                    SavedAnalyzedGame.label.icontains(token, autoescape=True),
                    SavedAnalyzedGame.game_id.icontains(token, autoescape=True),
                )
            )

    game = SavedAnalyzedGame
    stmt = (
        select(
            game.id, game.game_id, game.label, game.depth, game.dashboard_href, game.analyzed_at,
            game.platform, game.played_at, review_service.list_summary(),
        )
        .where(*where_clause)
        .order_by(game.analyzed_at.desc(), game.id.desc())
    )
    rows, total = await activity_page(db, stmt, page, page_size)
    return SavedAnalyzedGameListResponse(
        total=total,
        items=[_to_saved_analyzed_game_item(row) for row in rows],
    )


async def get_my_analyzed_game_handler(
    *, db: AsyncSession, me: User, saved_game_id: str,
) -> SavedAnalyzedGameDetail:
    parsed_id = try_parse_uuid(saved_game_id)
    row = None
    if parsed_id is not None:
        row = await db.scalar(
            select(SavedAnalyzedGame).options(undefer(SavedAnalyzedGame.pgn)).where(
                SavedAnalyzedGame.id == parsed_id,
                SavedAnalyzedGame.user_id == me.id,
                SavedAnalyzedGame.expires_at > datetime.now(timezone.utc),
            )
        )
    if row is None:
        raise HTTPException(status_code=404, detail="Saved game not found")
    summary = row.summary or {}
    return SavedAnalyzedGameDetail(
        **_to_saved_analyzed_game_item(row).model_dump(), pgn=row.pgn,
        review_proof=summary.get("review_proof"), opponent_accuracy=summary.get("opponent_accuracy"),
        highlight_ply=summary.get("highlight_ply"),
    )


async def delete_my_analyzed_game_handler(
    *,
    request: Request,
    saved_game_id: str,
    db: AsyncSession,
    me: User,
) -> None:
    _ = request
    parsed_id = try_parse_uuid(saved_game_id)
    if parsed_id is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Saved game not found")

    deleted = await db.scalar(
        delete(SavedAnalyzedGame)
        .where(SavedAnalyzedGame.id == parsed_id, SavedAnalyzedGame.user_id == me.id)
        .returning(SavedAnalyzedGame.id)
    )
    if deleted is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Saved game not found")
    await db.commit()


async def _posts_page(db: AsyncSession, filters, page: int, page_size: int) -> MyPostListResponse:
    stmt = (
        select(
            Post.id, Post.public_id, Post.title, func.left(Post.body, 281).label("body_preview"),
            Post.created_at, Post.updated_at, Post.board_category, Post.thumbnail_image_url,
            Post.pgn_text, Post.fen_initial, Post.is_hidden, paper_summary(Post.paper),
        )
        .where(*filters)
        .order_by(Post.created_at.desc(), Post.id.desc())
    )
    rows, total = await activity_page(db, stmt, page, page_size)
    items = []
    for row in rows:
        item = MyPostListItem.model_validate(row)
        item.thumbnail_fen = thumbnail_fen_for_post(
            item.pgn_text, item.fen_initial, item.paper.ply if item.paper else None, published=not row.is_hidden,
        )
        items.append(item)
    return MyPostListResponse(total=total, items=items)


async def _comments_page(db: AsyncSession, filters, page: int, page_size: int) -> MyCommentListResponse:
    stmt = (
        select(
            Comment.id, Comment.body, Comment.created_at, Comment.post_id,
            Post.public_id.label("post_public_id"), Post.title.label("post_title"),
            Post.board_category.label("post_board_category"),
        )
        .join(Post, Post.id == Comment.post_id)
        .where(*filters)
        .order_by(Comment.created_at.desc(), Comment.id.desc())
    )
    rows, total = await activity_page(db, stmt, page, page_size)
    return MyCommentListResponse(
        total=total, items=[MyCommentListItem.model_validate(row, from_attributes=True) for row in rows],
    )


async def get_my_posts_handler(
    *,
    db: AsyncSession,
    me: User,
    page: int,
    page_size: int,
    forum_only: bool = False,
    q: str | None = None,
) -> MyPostListResponse:
    where_posts = [Post.author_id == me.id, Post.deleted_at.is_(None)]
    if forum_only:
        where_posts.extend([Post.board_category.is_(None), Post.is_hidden.is_(False)])
    search = (q or "").strip()
    if search:
        where_posts.append(or_(
            Post.title.icontains(search, autoescape=True),
            Post.paper["opening"].as_string().icontains(search, autoescape=True),
            Post.pgn_text.icontains(search, autoescape=True),
        ))
    return await _posts_page(db, where_posts, page, page_size)


async def get_my_comments_handler(
    *,
    db: AsyncSession,
    me: User,
    page: int,
    page_size: int,
) -> MyCommentListResponse:
    where_comments = (
        Comment.author_id == me.id,
        Comment.deleted_at.is_(None),
        Post.deleted_at.is_(None),
        # Keep my moderated history without exposing someone else's hidden title.
        or_(Post.is_hidden.is_(False), Post.author_id == me.id),
    )
    return await _comments_page(db, where_comments, page, page_size)


async def _profile_user(db: AsyncSession, user_id: str) -> User:
    uid = try_parse_uuid(user_id)
    user = await db.get(User, uid) if uid else await db.scalar(select(User).where(User.public_id == user_id))
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return user


async def get_public_cards_handler(
    *, db: AsyncSession, user_id: str, page: int, page_size: int,
) -> BrilliantCardList:
    user = await _profile_user(db, user_id)
    if not (user.profile_public and user.collection_public):
        raise HTTPException(status_code=404, detail="Collection not found")
    return await review_service.list_cards(db, user.id, page, page_size)


async def get_user_public_profile_handler(
    *,
    request: Request,
    user_id: str,
    db: AsyncSession,
    me: User | None,
    posts_page: int,
    posts_page_size: int,
    comments_page: int,
    comments_page_size: int,
) -> UserPublicProfileResponse:
    _ = request
    user = await _profile_user(db, user_id)

    is_owner = me is not None and me.id == user.id
    activity_visible = bool(user.profile_public or is_owner)
    if not activity_visible:
        return UserPublicProfileResponse(
            id=user.id,
            public_id=user.public_id,
            display_name=user.display_name,
            avatar_url=None,
            profile_public=False,
            activity_visible=False,
            posts=[],
            comments=[],
            posts_total=0,
            comments_total=0,
        )

    where_posts = (
        Post.author_id == user.id,
        Post.deleted_at.is_(None),
        Post.is_hidden.is_(False),
    )
    posts = await _posts_page(db, where_posts, posts_page, posts_page_size)
    where_comments = (
        Comment.author_id == user.id,
        Comment.deleted_at.is_(None),
        Comment.is_hidden.is_(False),
        Post.deleted_at.is_(None),
        Post.is_hidden.is_(False),
    )
    comments = await _comments_page(db, where_comments, comments_page, comments_page_size)
    show_collection = user.profile_public and getattr(user, "collection_public", False)
    return UserPublicProfileResponse(
        id=user.id,
        public_id=user.public_id,
        display_name=user.display_name,
        avatar_url=user.avatar_url,
        profile_public=user.profile_public,
        activity_visible=True,
        customization=getattr(user, "customization", {}),
        collection_public=show_collection,
        collection_count=await review_service.collection_count(db, user.id) if show_collection else None,
        posts_total=posts.total,
        comments_total=comments.total,
        posts=posts.items,
        comments=comments.items,
    )


async def upload_forum_image_handler(
    *,
    request: Request,
    file: UploadFile,
    me: User,
) -> UploadResponse:
    _ = me
    try:
        data = await read_upload_bytes_with_limit(file, max_bytes=IMAGE_BYTES)
    finally:
        await file.close()
    data, mime = await run_in_threadpool(sanitize_upload_image_bytes, data)
    if len(data) > IMAGE_BYTES:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="File too large")
    name = file.filename or "upload"
    url = await upload_image_bytes(
        data,
        content_type=mime,
        original_filename=name,
        public_base_url=str(request.base_url),
        object_prefix="forum-post",
    )
    return UploadResponse(url=url, content_type=mime)
