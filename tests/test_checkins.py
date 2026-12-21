from datetime import timedelta

from oppfilter.checkins import answer_checkin, checkin_job
from oppfilter.clock import now
from oppfilter.models import ACTIVE, FREE, TRIAL, Checkin, User, UserProfile
from tests.clockutil import freeze_clock
from tests.fakes.telegram import FakeBot


async def _free_user(session, telegram_id: int, *, onboarded, tz="UTC", **kw):
    user = User(
        telegram_id=telegram_id,
        subscription_status=kw.pop("status", FREE),
        onboarded_at=onboarded,
        tz=tz,
        lang=kw.pop("lang", "en"),
        **kw,
    )
    session.add(user)
    await session.flush()
    session.add(UserProfile(user_id=user.id, interest_tags=["startups"], birth_year=2006))
    await session.flush()
    return user


async def test_yes_resolves_checkin(session):
    user = await _free_user(session, 1, onboarded=now() - timedelta(days=8))
    session.add(Checkin(user_id=user.id, round=1, sent_at=now()))
    await session.flush()
    await answer_checkin(session, user, "yes")
    assert user.paused is False


async def test_no_pauses_free_user(session):
    user = await _free_user(session, 2, onboarded=now() - timedelta(days=8))
    session.add(Checkin(user_id=user.id, round=1, sent_at=now()))
    await session.flush()
    bot = FakeBot()
    await answer_checkin(session, user, "no", bot)
    assert user.paused is True
    assert user.pause_reason == "not_needed"


async def test_trial_users_are_not_checked_in(session, monkeypatch):
    user = User(
        telegram_id=3,
        subscription_status=TRIAL,
        onboarded_at=now() - timedelta(days=8),
        trial_ends_at=now() + timedelta(days=1),
        tz="UTC",
    )
    session.add(user)
    await session.flush()
    session.add(UserProfile(user_id=user.id, interest_tags=["startups"], birth_year=2006))
    await session.commit()
    frozen = now().replace(hour=12)
    freeze_clock(monkeypatch, frozen)
    bot = FakeBot()
    sent = await checkin_job(bot)
    assert sent == 0
    assert bot.texts == []


async def test_day_7_sends_round_one_once(session, monkeypatch):
    frozen = now().replace(hour=12, minute=0, second=0, microsecond=0)
    freeze_clock(monkeypatch, frozen)
    await _free_user(session, 4, onboarded=frozen - timedelta(days=7))
    await session.commit()
    bot = FakeBot()
    assert await checkin_job(bot) == 1
    assert await checkin_job(bot) == 0


async def test_yes_then_next_due_on_day_14(session, monkeypatch):
    day7 = now().replace(hour=12, minute=0, second=0, microsecond=0)
    freeze_clock(monkeypatch, day7)
    user = await _free_user(session, 5, onboarded=day7 - timedelta(days=7))
    await session.commit()
    bot = FakeBot()
    assert await checkin_job(bot) == 1
    from oppfilter.db import session_scope

    async with session_scope() as s:
        db_user = await s.get(User, user.id)
        await answer_checkin(s, db_user, "yes", bot)
    day14 = day7 + timedelta(days=7)
    freeze_clock(monkeypatch, day14)
    bot2 = FakeBot()
    assert await checkin_job(bot2) == 1


async def test_no_answer_day_10_sends_round_two(session, monkeypatch):
    day7 = now().replace(hour=12, minute=0, second=0, microsecond=0)
    freeze_clock(monkeypatch, day7)
    await _free_user(session, 6, onboarded=day7 - timedelta(days=7))
    await session.commit()
    bot = FakeBot()
    assert await checkin_job(bot) == 1
    freeze_clock(monkeypatch, day7 + timedelta(days=3))
    bot2 = FakeBot()
    assert await checkin_job(bot2) == 1
    assert any("Last reminder" in text or "Останнє" in text for text in bot2.texts)


async def test_no_answer_day_13_pauses_and_notifies_admin(session, monkeypatch):
    monkeypatch.setenv("ADMIN_IDS", "99")
    from oppfilter.config import get_settings
    from oppfilter.notify_admin import reset_dedup

    get_settings.cache_clear()
    reset_dedup()
    day7 = now().replace(hour=12, minute=0, second=0, microsecond=0)
    freeze_clock(monkeypatch, day7)
    user = await _free_user(session, 7, onboarded=day7 - timedelta(days=7))
    await session.commit()
    bot = FakeBot()
    await checkin_job(bot)
    freeze_clock(monkeypatch, day7 + timedelta(days=3))
    await checkin_job(bot)
    freeze_clock(monkeypatch, day7 + timedelta(days=6))
    await checkin_job(bot)
    from sqlalchemy import select

    from oppfilter.db import session_scope

    async with session_scope() as s:
        db_user = await s.scalar(select(User).where(User.telegram_id == 7))
        assert db_user.paused is True
        assert db_user.pause_reason == "inactive"
    assert any("silent" in text for text in bot.texts)
    get_settings.cache_clear()
    reset_dedup()
    assert user.id


async def test_no_notifies_admin_immediately(session, monkeypatch):
    monkeypatch.setenv("ADMIN_IDS", "99")
    from oppfilter.config import get_settings
    from oppfilter.notify_admin import reset_dedup

    get_settings.cache_clear()
    reset_dedup()
    user = await _free_user(session, 8, onboarded=now() - timedelta(days=8))
    session.add(Checkin(user_id=user.id, round=1, sent_at=now()))
    await session.commit()
    bot = FakeBot()
    from oppfilter.db import session_scope

    async with session_scope() as s:
        db_user = await s.get(User, user.id)
        await answer_checkin(s, db_user, "no", bot)
        assert db_user.paused is True
    assert any("don't need" in text or "says they" in text for text in bot.texts)
    get_settings.cache_clear()
    reset_dedup()


async def test_blocked_bot_pauses_user(session, monkeypatch):
    frozen = now().replace(hour=12, minute=0, second=0, microsecond=0)
    freeze_clock(monkeypatch, frozen)
    await _free_user(session, 9, onboarded=frozen - timedelta(days=7))
    await session.commit()
    bot = FakeBot()
    bot.forbid(9)
    await checkin_job(bot)
    from sqlalchemy import select

    from oppfilter.db import session_scope

    async with session_scope() as s:
        db_user = await s.scalar(select(User).where(User.telegram_id == 9))
        assert db_user.paused is True
        assert db_user.pause_reason == "inactive"


async def test_paid_user_keeps_until_period_end(session, monkeypatch):
    monkeypatch.setenv("CHECKIN_PAID_BEHAVIOR", "keep_until_period_end")
    from oppfilter.config import get_settings

    get_settings.cache_clear()
    user = await _free_user(
        session,
        10,
        onboarded=now() - timedelta(days=8),
        status=ACTIVE,
        subscription_until=now() + timedelta(days=20),
    )
    session.add(Checkin(user_id=user.id, round=1, sent_at=now()))
    from tests.factories import make_payment

    session.add(
        make_payment(user.id, charge_id="paid_ck", telegram_user_id=10, is_recurring=True)
    )
    await session.commit()
    bot = FakeBot()
    from oppfilter.db import session_scope

    async with session_scope() as s:
        db_user = await s.get(User, user.id)
        await answer_checkin(s, db_user, "no", bot)
        assert db_user.paused is False
        assert db_user.renewal_canceled is True
    get_settings.cache_clear()


async def test_quiet_hours_and_outside_window_skip(session, monkeypatch):
    frozen = now().replace(hour=8, minute=0, second=0, microsecond=0)
    freeze_clock(monkeypatch, frozen)
    early = await _free_user(session, 11, onboarded=frozen - timedelta(days=7), tz="UTC")
    await session.commit()
    bot = FakeBot()
    assert await checkin_job(bot) == 0
    from sqlalchemy import delete

    await session.execute(delete(User).where(User.id == early.id))
    await session.commit()
    frozen_ok = frozen.replace(hour=12)
    freeze_clock(monkeypatch, frozen_ok)
    user = await _free_user(
        session,
        12,
        onboarded=frozen_ok - timedelta(days=7),
        tz="UTC",
        quiet_from=11,
        quiet_to=13,
    )
    await session.commit()
    assert user.id
    assert await checkin_job(FakeBot()) == 0


async def test_checkin_job_is_idempotent(session, monkeypatch):
    frozen = now().replace(hour=12, minute=0, second=0, microsecond=0)
    freeze_clock(monkeypatch, frozen)
    await _free_user(session, 13, onboarded=frozen - timedelta(days=7))
    await session.commit()
    bot = FakeBot()
    assert await checkin_job(bot) == 1
    assert await checkin_job(bot) == 0
    assert len(bot.texts) == 1
