from datetime import timedelta

from oppfilter.checkins import answer_checkin, checkin_job
from oppfilter.clock import now
from oppfilter.models import FREE, TRIAL, Checkin, User
from tests.fakes.telegram import FakeBot


async def test_yes_resolves_checkin(session):
    user = User(
        telegram_id=1,
        subscription_status=FREE,
        onboarded_at=now() - timedelta(days=8),
    )
    session.add(user)
    await session.flush()
    session.add(Checkin(user_id=user.id, round=1, sent_at=now()))
    await session.flush()
    await answer_checkin(session, user, "yes")
    assert user.paused is False


async def test_no_pauses_free_user(session):
    user = User(
        telegram_id=2,
        subscription_status=FREE,
        onboarded_at=now() - timedelta(days=8),
    )
    session.add(user)
    await session.flush()
    session.add(Checkin(user_id=user.id, round=1, sent_at=now()))
    await session.flush()
    await answer_checkin(session, user, "no")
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
    await session.commit()
    frozen = now().replace(hour=12)
    monkeypatch.setattr("oppfilter.checkins.now", lambda: frozen)
    monkeypatch.setattr("oppfilter.clock.now", lambda: frozen)
    bot = FakeBot()
    sent = await checkin_job(bot)
    assert sent == 0
    assert bot.texts == []


async def test_day_7_sends_round_one_once(session, monkeypatch):
    frozen = now().replace(hour=12, minute=0, second=0, microsecond=0)
    monkeypatch.setattr("oppfilter.checkins.now", lambda: frozen)
    monkeypatch.setattr("oppfilter.clock.now", lambda: frozen)
    user = User(
        telegram_id=4,
        subscription_status=FREE,
        onboarded_at=frozen - timedelta(days=7),
        tz="UTC",
        lang="en",
    )
    session.add(user)
    await session.commit()
    bot = FakeBot()
    assert await checkin_job(bot) == 1
    assert await checkin_job(bot) == 0
