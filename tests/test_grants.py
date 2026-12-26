"""Free-access grant edge cases."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select

from oppfilter.access import (
    claim_grant_on_start,
    grant_free,
    normalize_username,
    revoke_free,
)
from oppfilter.clock import now
from oppfilter.models import ACTIVE, FREE, TRIAL, AccessGrant, User
from tests.fakes.telegram import make_message


def test_normalize_username():
    assert normalize_username("@Friend_One") == "friend_one"
    assert normalize_username("https://t.me/Friend_One") == "friend_one"
    assert normalize_username("ab") is None


async def test_grant_before_user_exists_then_claim(session):
    result = await grant_free(session, username="@friend_one", by_admin_id=1)
    assert result.status == "created"
    user = User(telegram_id=8001, username="friend_one", subscription_status=TRIAL)
    session.add(user)
    await session.flush()
    tg = make_message(8001, "/start", username="Friend_One").from_user
    await claim_grant_on_start(session, tg)
    await session.flush()
    assert user.subscription_status == FREE
    grant = await session.scalar(select(AccessGrant))
    assert grant.claimed_user_id == user.id


async def test_grant_by_id_without_username(session):
    user = User(telegram_id=8002, subscription_status=TRIAL, onboarded_at=now())
    session.add(user)
    await session.flush()
    result = await grant_free(session, telegram_id=8002, by_admin_id=1)
    assert result.status == "upgraded_existing"
    assert user.subscription_status == FREE


async def test_second_grant_is_noop(session):
    await grant_free(session, username="friend_two", by_admin_id=1)
    again = await grant_free(session, username="@Friend_Two", by_admin_id=1)
    assert again.status == "already_granted"


async def test_revoke_falls_back_to_paid(session):
    t = now()
    user = User(
        telegram_id=8003,
        username="paidfriend",
        subscription_status=FREE,
        subscription_until=t + timedelta(days=10),
        onboarded_at=t,
    )
    session.add(user)
    await session.flush()
    await grant_free(session, username="paidfriend", telegram_id=8003, by_admin_id=1)
    fallback = await revoke_free(session, username="paidfriend", by_admin_id=1)
    assert fallback == ACTIVE
    assert user.subscription_status == ACTIVE


async def test_free_users_have_active_grant(session):
    user = User(
        telegram_id=8004,
        username="keptfree",
        subscription_status=TRIAL,
        onboarded_at=now(),
    )
    session.add(user)
    await session.flush()
    await grant_free(session, username="keptfree", by_admin_id=1)
    free_users = list(
        (
            await session.execute(select(User).where(User.subscription_status == FREE))
        ).scalars()
    )
    for u in free_users:
        grant = await session.scalar(
            select(AccessGrant).where(
                AccessGrant.revoked_at.is_(None),
                AccessGrant.claimed_user_id == u.id,
            )
        )
        assert grant is not None
