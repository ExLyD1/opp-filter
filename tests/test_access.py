"""Trial starts at onboarding completion, not at /start."""

from __future__ import annotations

from datetime import timedelta

from oppfilter.clock import now
from oppfilter.models import TRIAL, User, UserProfile
from tests.fakes.telegram import make_message


async def test_start_does_not_begin_trial(session):
    from unittest.mock import AsyncMock, patch

    from aiogram.fsm.context import FSMContext
    from aiogram.fsm.storage.base import StorageKey
    from aiogram.fsm.storage.memory import MemoryStorage

    from oppfilter.bot.onboarding import start

    msg = make_message(7001, "/start")
    storage = MemoryStorage()
    state = FSMContext(
        storage=storage, key=StorageKey(bot_id=1, chat_id=7001, user_id=7001)
    )
    with patch.object(type(msg), "answer", new_callable=AsyncMock):
        await start(msg, state)

    from sqlalchemy import select

    user = await session.scalar(select(User).where(User.telegram_id == 7001))
    # start() uses its own session_scope; re-query via a fresh look
    from oppfilter.db import session_scope

    async with session_scope() as s:
        user = await s.scalar(select(User).where(User.telegram_id == 7001))
        assert user is not None
        assert user.subscription_status == TRIAL
        assert user.trial_ends_at is None
        assert user.onboarded_at is None
        assert user.is_entitled(now()) is False


async def test_finish_setup_starts_trial_once(session):
    from datetime import timedelta as td

    from sqlalchemy import select

    from oppfilter.bot.onboarding import finish_setup
    from oppfilter.config import get_settings
    from oppfilter.db import session_scope
    from oppfilter.models import UserProfile

    async with session_scope() as s:
        user = User(telegram_id=7002, subscription_status=TRIAL)
        s.add(user)
        await s.flush()
        s.add(UserProfile(user_id=user.id, interest_tags=["startups"], birth_year=2006))

    from unittest.mock import AsyncMock, patch

    msg = make_message(7002, "done")
    with patch.object(type(msg), "answer", new_callable=AsyncMock):
        await finish_setup(msg)
        await finish_setup(msg)

    async with session_scope() as s:
        user = await s.scalar(select(User).where(User.telegram_id == 7002))
        assert user.onboarded_at is not None
        assert user.trial_ends_at is not None
        delta = user.trial_ends_at - user.onboarded_at
        assert abs(delta - td(days=get_settings().trial_days)) < td(seconds=2)
        first_end = user.trial_ends_at

    with patch.object(type(msg), "answer", new_callable=AsyncMock):
        await finish_setup(msg)
    async with session_scope() as s:
        user = await s.scalar(select(User).where(User.telegram_id == 7002))
        assert user.trial_ends_at == first_end


def test_entitlement_flips_at_trial_end():
    t = now()
    user = User(
        telegram_id=1,
        subscription_status=TRIAL,
        onboarded_at=t,
        trial_ends_at=t + timedelta(days=7),
    )
    user.profile = UserProfile(user_id=1, interest_tags=["startups"], birth_year=2006)
    assert user.is_entitled(t + timedelta(days=6))
    assert not user.is_entitled(t + timedelta(days=7, seconds=1))
