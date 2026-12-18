"""Signup: email normalization, masking, duplicate detection."""

from __future__ import annotations

import uuid

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models.forum import User


def provider_identity(claims: dict) -> tuple[str, str]:
    provider = str(claims.get("provider") or "").strip()
    account_id = str(claims.get("provider_account_id") or "").strip()
    if not provider or not account_id:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid token: missing provider identity",
        )
    return provider, account_id


async def lock_profile(db: AsyncSession, me: User) -> User:
    # A waiting request must re-read consent, avatar sync and cooldown flags,
    # even when SQLAlchemy already has the user in its identity map.
    current = await db.get(User, me.id, with_for_update=True, populate_existing=True)
    if current is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Account no longer available")
    return current


def normalize_email(value: str | None) -> str | None:
    if value is None:
        return None
    s = str(value).strip().lower()
    return s or None


def mask_email_for_display(email: str) -> str:
    """Mask local part for privacy; keep domain visible."""
    email = email.strip()
    if "@" not in email:
        return "***"
    local, _, domain = email.rpartition("@")
    if not local:
        return f"***@{domain}"
    keep = min(2, len(local))
    prefix = local[:keep]
    return f"{prefix}{'*' * max(3, len(local) - keep)}@{domain}"


async def has_email_conflict(db: AsyncSession, my_user_id: uuid.UUID, email_normalized: str) -> bool:
    conflict = select(User.id).where(User.id != my_user_id, func.lower(User.email) == email_normalized)
    return bool(await db.scalar(select(conflict.exists())))


def duplicate_email_message(masked_email: str) -> str:
    return f"{masked_email}(으)로 이미 가입되어 있습니다."
