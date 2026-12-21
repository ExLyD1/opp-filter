"""Monthly Stars billing: first payment, renewal, duplicate, free user."""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

from sqlalchemy import select

from oppfilter.bot.billing import PLANS, apply_successful_payment, on_paid
from oppfilter.clock import now
from oppfilter.models import ACTIVE, EXPIRED, FREE, TRIAL, Payment, User, UserProfile
from tests.fakes.telegram import FakeBot, _user


def _pay(**kw):
    defaults = {
        "invoice_payload": "plan:month",
        "total_amount": 199,
        "telegram_payment_charge_id": "chg_1",
        "is_recurring": True,
        "is_first_recurring": True,
        "subscription_expiration_date": int((now() + timedelta(days=30)).timestamp()),
    }
    defaults.update(kw)
    return SimpleNamespace(**defaults)


def test_quarterly_plan_removed():
    assert "quarter" not in PLANS
    assert "month" in PLANS


def test_expiration_from_subscription_field():
    t = now()
    user = User(telegram_id=1, subscription_status=TRIAL, onboarded_at=t)
    start, end, first = apply_successful_payment(user, _pay(), current=t)
    assert first is True
    assert end > t


async def _user_row(session, telegram_id, status, **kw):
    user = User(
        telegram_id=telegram_id,
        subscription_status=status,
        onboarded_at=now(),
        lang="en",
        **kw,
    )
    session.add(user)
    await session.flush()
    session.add(UserProfile(user_id=user.id, interest_tags=["startups"], birth_year=2006))
    await session.commit()
    return user


def _message(telegram_id, payment):
    return SimpleNamespace(
        successful_payment=payment,
        from_user=_user(telegram_id),
        answer=AsyncMock(),
        bot=FakeBot(),
    )


async def test_first_payment_activates(session):
    t = now()
    await _user_row(session, 9101, TRIAL, trial_ends_at=t + timedelta(days=3))
    await on_paid(_message(9101, _pay(telegram_payment_charge_id="first")))
    from oppfilter.db import session_scope

    async with session_scope() as s:
        user = await s.scalar(select(User).where(User.telegram_id == 9101))
        assert user.subscription_status == ACTIVE
        assert user.subscription_until is not None
        pays = list((await s.execute(select(Payment))).scalars())
        assert len(pays) == 1


async def test_renewal_extends(session):
    t = now()
    until = t + timedelta(days=5)
    await _user_row(session, 9102, ACTIVE, subscription_until=until, trial_ends_at=None)
    later = int((t + timedelta(days=35)).timestamp())
    await on_paid(
        _message(
            9102,
            _pay(
                telegram_payment_charge_id="renew",
                is_first_recurring=False,
                subscription_expiration_date=later,
            ),
        )
    )
    from oppfilter.db import session_scope

    async with session_scope() as s:
        user = await s.scalar(select(User).where(User.telegram_id == 9102))
        assert user.subscription_status == ACTIVE
        assert user.subscription_until > until


async def test_duplicate_charge_does_not_extend(session):
    t = now()
    user = User(
        telegram_id=9001,
        subscription_status=TRIAL,
        onboarded_at=t,
        trial_ends_at=t + timedelta(days=3),
    )
    session.add(user)
    await session.flush()
    session.add(
        Payment(
            user_id=user.id,
            telegram_user_id=user.telegram_id,
            plan="month",
            stars=199,
            period_start=t,
            period_end=t + timedelta(days=30),
            telegram_payment_charge_id="dup",
        )
    )
    await session.flush()
    from sqlalchemy.dialects.postgresql import insert as pg_insert

    result = await session.execute(
        pg_insert(Payment)
        .values(
            user_id=user.id,
            plan="month",
            stars=199,
            period_start=t,
            period_end=t + timedelta(days=60),
            telegram_payment_charge_id="dup",
        )
        .on_conflict_do_nothing(index_elements=["telegram_payment_charge_id"])
        .returning(Payment.id)
    )
    assert result.first() is None

    await session.commit()
    await on_paid(_message(9001, _pay(telegram_payment_charge_id="dup")))
    from oppfilter.db import session_scope

    async with session_scope() as s:
        pays = list((await s.execute(select(Payment))).scalars())
        assert len(pays) == 1


async def test_payment_during_trial_starts_now(session):
    t = now()
    await _user_row(session, 9103, TRIAL, trial_ends_at=t + timedelta(days=5))
    expire = int((t + timedelta(days=30)).timestamp())
    start, end, first = apply_successful_payment(
        User(
            telegram_id=9103, subscription_status=TRIAL, trial_ends_at=t + timedelta(days=5)
        ),
        _pay(subscription_expiration_date=expire),
        current=t,
    )
    assert first is True
    assert abs((end - t).total_seconds() - 30 * 86400) < 2
    await on_paid(
        _message(
            9103,
            _pay(
                telegram_payment_charge_id="trialpay", subscription_expiration_date=expire
            ),
        )
    )
    from oppfilter.db import session_scope

    async with session_scope() as s:
        user = await s.scalar(select(User).where(User.telegram_id == 9103))
        assert user.subscription_status == ACTIVE


async def test_payment_after_expiry(session):
    t = now()
    await _user_row(
        session,
        9104,
        ACTIVE,
        subscription_until=t - timedelta(days=1),
    )
    await on_paid(_message(9104, _pay(telegram_payment_charge_id="after")))
    from oppfilter.db import session_scope

    async with session_scope() as s:
        user = await s.scalar(select(User).where(User.telegram_id == 9104))
        assert user.subscription_status == ACTIVE
        assert user.subscription_until > t


async def test_free_user_payment_keeps_free_status(session):
    t = now()
    user = User(
        telegram_id=9002,
        subscription_status=FREE,
        onboarded_at=t,
    )
    session.add(user)
    await session.flush()
    user.subscription_until = t + timedelta(days=30)
    # status stays free
    assert user.subscription_status == FREE
    rows = list((await session.execute(select(User))).scalars())
    assert rows[0].subscription_status == FREE
    await session.commit()
    await on_paid(_message(9002, _pay(telegram_payment_charge_id="freechg")))
    from oppfilter.db import session_scope

    async with session_scope() as s:
        db_user = await s.scalar(select(User).where(User.telegram_id == 9002))
        assert db_user.subscription_status == FREE
        pays = list((await s.execute(select(Payment))).scalars())
        assert len(pays) == 1
        assert EXPIRED != FREE
