from typing import Annotated

from fastapi import Depends, Header, HTTPException, Path, Query, Request, status
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import decode_access_token
from app.db.models.forum import User
from app.db.session import get_async_session
from app.shared.public_ids import next_unique_user_public_id
from app.shared.protected_admin import is_protected_admin_email, protected_admin_display_name
from app.shared.signup_helpers import lock_profile, mask_email_for_display, provider_identity

PageNumber = Annotated[int, Query(ge=1, le=100_000)]
TEXT_PATTERN = r"^[^\x00]*$"
LookupKey = Annotated[str, Path(pattern=TEXT_PATTERN)]


def _bearer_token(authorization: str | None) -> str | None:
    if not authorization:
        return None
    parts = authorization.split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        return None
    return parts[1].strip() or None


async def get_token_payload(
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
) -> dict:
    token = _bearer_token(authorization)
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )
    return decode_access_token(token)


async def get_optional_token_payload(
    request: Request,
    authorization: Annotated[str | None, Header(alias="Authorization")] = None,
) -> dict | None:
    if authorization is None:
        return None
    try:
        return await get_token_payload(authorization)
    except HTTPException as exc:
        # Public reads tolerate expired sessions. Never turn a signed write into
        # an anonymous one: the client needs a 401 to renew and retry as its owner.
        if request.method in {"GET", "HEAD"} and exc.status_code == 401:
            return None
        raise


async def upsert_user_from_claims(db: AsyncSession, claims: dict) -> User:
    """OAuth login bootstrap/update.

    If a different provider already owns the same completed email, reject the sign-in.
    If the duplicate row is still incomplete, clean it up so the user can retry cleanly.
    """
    provider, provider_account_id = provider_identity(claims)
    email = claims.get("email")
    if email is not None:
        email = str(email).strip() or None
    display_name = str(claims.get("name") or claims.get("email") or "User").strip() or "User"
    avatar = claims.get("picture")
    if avatar is not None:
        avatar = str(avatar).strip() or None

    identity = select(User).where(User.provider == provider, User.provider_account_id == provider_account_id)
    user = (await db.execute(identity)).scalar_one_or_none()

    if email:
        # Reuse the signup index, but never extend incomplete-account cleanup
        # to a different spelling of the address or an ambiguous set of rows.
        conflicts = (await db.execute(
            select(User.id, User.signup_completed).where(
                func.lower(User.email) == func.lower(email),
                User.email == email,
                ~((User.provider == provider) & (User.provider_account_id == provider_account_id)),
            ).limit(2)
        )).all()
        if conflicts and (len(conflicts) > 1 or conflicts[0].signup_completed or not await db.scalar(
            delete(User).where(
                User.id == conflicts[0].id, User.email == email, User.signup_completed.is_(False),
            ).returning(User.id)
        )):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "EMAIL_CONFLICT",
                    "masked_email": mask_email_for_display(email),
                },
            )

    try:
        if user is None:
            # The first authenticated page can start several requests in parallel.
            # Only the provider identity conflict represents the same account.
            user = await db.scalar(
                insert(User).values(
                    public_id=await next_unique_user_public_id(db),
                    provider=provider, provider_account_id=provider_account_id,
                    email=email, display_name=display_name, avatar_url=avatar,
                ).on_conflict_do_nothing(constraint="uq_user_provider_account").returning(User)
            )
            if user is None:
                user = (await db.execute(identity)).scalar_one()

        # Most API calls carry the same claims. Lock only if the provider
        # would write, then honor any signup or custom photo saved meanwhile.
        protected = is_protected_admin_email(email)
        if protected:
            display_name = protected_admin_display_name()
        if (
            user.email != email
            or (user.avatar_sync_oauth and user.avatar_url != avatar)
            or ((protected or not user.signup_completed) and user.display_name != display_name)
            or (protected and user.role != "admin")
        ):
            user = await lock_profile(db, user)
            user.email = email
            if user.avatar_sync_oauth:
                user.avatar_url = avatar
            if protected or not user.signup_completed:
                user.display_name = display_name
            if protected:
                user.role = "admin"

        # The request session keeps loaded attributes after commit. Do not start
        # another transaction (and hold a connection through an SSE response).
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="계정 정보를 동기화하는 중 충돌이 발생했습니다. 잠시 후 다시 시도해 주세요.",
        ) from exc
    return user


async def get_current_user(
    claims: Annotated[dict, Depends(get_token_payload)],
    db: Annotated[AsyncSession, Depends(get_async_session)],
) -> User:
    return await upsert_user_from_claims(db, claims)


async def get_current_user_completed(
    user: Annotated[User, Depends(get_current_user)],
) -> User:
    if not user.signup_completed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Signup required",
        )
    return user


async def get_current_admin(
    user: Annotated[User, Depends(get_current_user_completed)],
) -> User:
    if user.role not in ("admin", "moderator"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin role required",
        )
    return user


async def get_optional_current_user(
    claims: Annotated[dict | None, Depends(get_optional_token_payload)],
    db: Annotated[AsyncSession, Depends(get_async_session)],
) -> User | None:
    if not claims:
        return None
    return await upsert_user_from_claims(db, claims)
