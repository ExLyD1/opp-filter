"""One paywall per expiry; resubscribe resumes; profile and channels stay."""

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

from sqlalchemy import select

from oppfilter.bot.billing import on_paid
from oppfilter.clock import now
from oppfilter.digest import run_digests, send_paywalls
from oppfilter.models import ACTIVE, TRIAL, Payment, User, UserChannel, UserProfile
from tests.clockutil import freeze_clock
from tests.factories import make_channel, make_profile, make_user
from tests.fakes.telegram import FakeBot, _user
from tests.test_billing import _pay


async def test_one_paywall_per_expiry_and_resubscribe(session, monkeypatch):
    frozen = now().replace(hour=8, minute=5, second=0, microsecond=0)
    freeze_clock(monkeypatch, frozen)
    monkeypatch.setattr("oppfilter.notifier.SECONDS_BETWEEN_MESSAGES", 0)
    user = make_user(telegram_id=9201, status=TRIAL, at=frozen - timedelta(days=8))
    user.trial_ends_at = frozen - timedelta(hours=1)
    user.tz = "UTC"
    session.add(user)
    await session.flush()
    session.add(make_profile(user.id))
    channel = make_channel()
    session.add(channel)
    await session.flush()
    session.add(UserChannel(user_id=user.id, channel_id=channel.id))
    await session.commit()

    bot = FakeBot()
    await send_paywalls(bot)
    await send_paywalls(bot)
    paywalls = [t for t in bot.texts if "trial" in t.lower() or "пробний" in t.lower()]
    assert len(paywalls) == 1

    await run_digests(FakeBot())

    msg = SimpleNamespace(
        successful_payment=_pay(telegram_payment_charge_id="resume1"),
        from_user=_user(9201),
        answer=AsyncMock(),
        bot=FakeBot(),
    )
    await on_paid(msg)

    from oppfilter.db import session_scope

    async with session_scope() as s:
        db_user = await s.scalar(select(User).where(User.telegram_id == 9201))
        profile = await s.scalar(
            select(UserProfile).where(UserProfile.user_id == db_user.id)
        )
        links = list(
            (
                await s.execute(
                    select(UserChannel).where(UserChannel.user_id == db_user.id)
                )
            ).scalars()
        )
        assert db_user.subscription_status == ACTIVE
        assert db_user.paywall_sent_at is None
        assert profile is not None
        assert profile.interest_tags == ["startups"]
        assert len(links) == 1
        pays = list((await s.execute(select(Payment))).scalars())
        assert len(pays) == 1
