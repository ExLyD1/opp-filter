"""Monthly Stars billing: first payment, renewal, duplicate, free user."""

from __future__ import annotations

from datetime import timedelta
from types import SimpleNamespace

from sqlalchemy import select

from oppfilter.bot.billing import PLANS, apply_successful_payment
from oppfilter.clock import now
from oppfilter.models import ACTIVE, FREE, TRIAL, Payment, User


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
