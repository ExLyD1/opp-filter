"""Grant-before-user and delete-user end-to-end flows."""

from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from sqlalchemy import select

from oppfilter.access import grant_free, revoke_free
from oppfilter.bot.admin import hard_delete_user
from oppfilter.bot.onboarding import finish_setup, start
from oppfilter.clock import now
from oppfilter.models import (
    EXPIRED,
    FREE,
    AccessGrant,
    Payment,
    User,
    UserChannel,
    UserProfile,
)
from tests.factories import make_channel, make_payment
from tests.fakes.telegram import make_message
from tests.handler_support import Recorder, patch_replies


def _state(uid: int) -> FSMContext:
    return FSMContext(
        storage=MemoryStorage(), key=StorageKey(bot_id=1, chat_id=uid, user_id=uid)
    )


async def test_grant_before_user_exists_end_to_end(session, monkeypatch):
    recorder = Recorder()
    patch_replies(monkeypatch, recorder)
    await grant_free(session, username="@friend_e2e", by_admin_id=1)
    await session.commit()

    uid = 8101
    await start(make_message(uid, "/start", username="friend_e2e"), _state(uid))
    from oppfilter.db import session_scope

    async with session_scope() as s:
        user = await s.scalar(select(User).where(User.telegram_id == uid))
        assert user.subscription_status == FREE
        s.add(UserProfile(user_id=user.id, interest_tags=["startups"], birth_year=2006))
        s.add(make_channel("e2epack"))
    async with session_scope() as s:
        user = await s.scalar(select(User).where(User.telegram_id == uid))
        user.profile = await s.scalar(
            select(UserProfile).where(UserProfile.user_id == user.id)
        )
    await finish_setup(make_message(uid, "done", username="friend_e2e"))
    async with session_scope() as s:
        user = await s.scalar(select(User).where(User.telegram_id == uid))
        user.profile = await s.scalar(
            select(UserProfile).where(UserProfile.user_id == user.id)
        )
        assert user.subscription_status == FREE
        assert user.is_entitled(now())
        assert user.trial_ends_at is None
        fallback = await revoke_free(s, username="friend_e2e", by_admin_id=1)
        assert fallback == EXPIRED
        assert user.subscription_status == EXPIRED


async def test_delete_cascades_payments_survive_re_start(session, monkeypatch):
    recorder = Recorder()
    patch_replies(monkeypatch, recorder)
    user = User(
        telegram_id=8201, username="gone_user", subscription_status=FREE, onboarded_at=now()
    )
    session.add(user)
    await session.flush()
    session.add(UserProfile(user_id=user.id, interest_tags=["startups"], birth_year=2006))
    channel = make_channel("delchan")
    session.add(channel)
    await session.flush()
    session.add(UserChannel(user_id=user.id, channel_id=channel.id))
    session.add(make_payment(user.id, charge_id="keep_pay", telegram_user_id=8201))
    session.add(
        AccessGrant(
            username="gone_user", telegram_id=8201, created_by=1, claimed_user_id=user.id
        )
    )
    await session.commit()

    from oppfilter.db import session_scope

    async with session_scope() as s:
        db_user = await s.scalar(select(User).where(User.telegram_id == 8201))
        await hard_delete_user(s, db_user)

    async with session_scope() as s:
        assert await s.scalar(select(User).where(User.telegram_id == 8201)) is None
        assert (
            await s.scalar(select(UserProfile).where(UserProfile.user_id == user.id))
            is None
        )
        pay = await s.scalar(
            select(Payment).where(Payment.telegram_payment_charge_id == "keep_pay")
        )
        assert pay is not None
        assert pay.user_id is None
        grant = await s.scalar(select(AccessGrant).where(AccessGrant.telegram_id == 8201))
        assert grant.revoked_at is not None

    await start(make_message(8201, "/start", username="gone_user"), _state(8201))
    async with session_scope() as s:
        fresh = await s.scalar(select(User).where(User.telegram_id == 8201))
        assert fresh is not None
        assert fresh.onboarded_at is None
        assert fresh.subscription_status != FREE
