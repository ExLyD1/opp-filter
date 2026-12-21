"""Free-access grants and username normalisation."""

from __future__ import annotations

import re
from dataclasses import dataclass

from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from oppfilter.clock import now
from oppfilter.models import ACTIVE, EXPIRED, FREE, TRIAL, AccessGrant, User

USERNAME_RE = re.compile(r"^[a-z0-9_]{5,32}$")


def normalize_username(raw: str | None) -> str | None:
    if raw is None:
        return None
    text = raw.strip()
    text = text.removeprefix("https://t.me/").removeprefix("http://t.me/")
    text = text.removeprefix("t.me/")
    text = text.lstrip("@").strip().lower()
    if not USERNAME_RE.match(text):
        return None
    return text


@dataclass
class GrantResult:
    status: str  # created | already_granted | upgraded_existing | invalid
    grant: AccessGrant | None = None
    user: User | None = None


async def _find_user(
    session: AsyncSession, *, username: str | None, telegram_id: int | None
) -> User | None:
    if telegram_id is not None:
        user = await session.scalar(select(User).where(User.telegram_id == telegram_id))
        if user:
            return user
    if username:
        return await session.scalar(select(User).where(User.username == username))
    return None


async def grant_free(
    session: AsyncSession,
    *,
    username: str | None = None,
    telegram_id: int | None = None,
    by_admin_id: int,
    note: str | None = None,
) -> GrantResult:
    uname = normalize_username(username) if username else None
    if username and uname is None and telegram_id is None:
        # numeric id passed as username
        if username.strip().isdigit():
            telegram_id = int(username.strip())
        else:
            return GrantResult("invalid")
    if uname is None and telegram_id is None:
        return GrantResult("invalid")

    existing = await session.scalar(
        select(AccessGrant).where(
            AccessGrant.revoked_at.is_(None),
            or_(
                AccessGrant.username == uname if uname else False,
                AccessGrant.telegram_id == telegram_id if telegram_id else False,
            ),
        )
    )
    user = await _find_user(session, username=uname, telegram_id=telegram_id)
    if existing:
        if user and user.subscription_status != FREE:
            user.subscription_status = FREE
            user.renewal_canceled = False
            existing.claimed_at = existing.claimed_at or now()
            existing.claimed_user_id = user.id
            return GrantResult("upgraded_existing", existing, user)
        return GrantResult("already_granted", existing, user)

    grant = AccessGrant(
        username=uname,
        telegram_id=telegram_id,
        note=note,
        created_by=by_admin_id,
    )
    session.add(grant)
    await session.flush()
    if user:
        user.subscription_status = FREE
        user.renewal_canceled = False
        grant.claimed_at = now()
        grant.claimed_user_id = user.id
        if uname:
            user.username = uname
        return GrantResult("upgraded_existing", grant, user)
    return GrantResult("created", grant, None)


async def claim_grant_on_start(session: AsyncSession, tg_user) -> User | None:
    telegram_id = tg_user.id
    raw_username = getattr(tg_user, "username", None)
    uname = normalize_username(raw_username) if raw_username else None
    display = (
        " ".join(
            x
            for x in (
                getattr(tg_user, "first_name", None),
                getattr(tg_user, "last_name", None),
            )
            if x
        )
        or None
    )

    user = await session.scalar(select(User).where(User.telegram_id == telegram_id))
    if user:
        user.username = uname
        user.display_name = display
        user.last_seen_at = now()

    grant = None
    if telegram_id is not None:
        grant = await session.scalar(
            select(AccessGrant).where(
                AccessGrant.revoked_at.is_(None),
                AccessGrant.telegram_id == telegram_id,
            )
        )
    if grant is None and uname:
        grant = await session.scalar(
            select(AccessGrant).where(
                AccessGrant.revoked_at.is_(None),
                AccessGrant.username == uname,
            )
        )
    if grant is None:
        return user

    if user is None:
        return user
    user.subscription_status = FREE
    user.renewal_canceled = False
    grant.claimed_at = grant.claimed_at or now()
    grant.claimed_user_id = user.id
    if grant.telegram_id is None:
        grant.telegram_id = telegram_id
    return user


async def revoke_free(
    session: AsyncSession,
    *,
    username: str | None = None,
    telegram_id: int | None = None,
    by_admin_id: int,
) -> str:
    uname = normalize_username(username) if username else None
    if username and uname is None and username.strip().isdigit():
        telegram_id = int(username.strip())
    grant = await session.scalar(
        select(AccessGrant).where(
            AccessGrant.revoked_at.is_(None),
            or_(
                AccessGrant.username == uname if uname else False,
                AccessGrant.telegram_id == telegram_id if telegram_id else False,
            ),
        )
    )
    if grant is None:
        return "not_found"
    grant.revoked_at = now()
    user = await _find_user(
        session,
        username=uname or grant.username,
        telegram_id=telegram_id or grant.telegram_id,
    )
    fallback = "none"
    if user and user.subscription_status == FREE:
        current = now()
        if user.subscription_until and user.subscription_until > current:
            user.subscription_status = ACTIVE
            fallback = ACTIVE
        elif user.trial_ends_at and user.trial_ends_at > current:
            user.subscription_status = TRIAL
            fallback = TRIAL
        else:
            user.subscription_status = EXPIRED
            fallback = EXPIRED
    return fallback
