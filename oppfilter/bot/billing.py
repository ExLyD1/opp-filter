"""
Billing via Telegram Stars.

Stars is not one option among several: Telegram requires digital goods sold in
bots to transact in Stars (currency tag XTR), matching App Store / Play Store
policy. Routing payment to an external processor would breach the bot terms.

Two constraints shape the plans below:

* `subscription_period` must be exactly 2592000 seconds (30 days) -- it is the
  only value Telegram accepts. So the monthly plan is a true recurring
  subscription, while the quarterly plan has to be a one-off invoice that
  grants 90 days.
* `pre_checkout_query` must be answered within 10 seconds or the payment
  fails, so that handler does no database work beyond what it must.

Payouts, for planning: via Fragment to a TON wallet, minimum 1,000 Stars, and
each batch is locked for 21 days after it is earned.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from aiogram import F, Router
from aiogram.filters import Command
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    LabeledPrice,
    Message,
    PreCheckoutQuery,
)
from sqlalchemy import select

from oppfilter import texts
from oppfilter.bot.common import get_user, main_kb
from oppfilter.config import get_settings
from oppfilter.db import session_scope
from oppfilter.models import ACTIVE, Payment, User

log = logging.getLogger(__name__)
router = Router()
_settings = get_settings()

MONTH_SECONDS = 2592000  # the only subscription_period Telegram accepts

PLANS = {
    "month": (texts.INVOICE_TITLE_MONTH, _settings.price_stars_monthly, 30, True),
    "quarter": (texts.INVOICE_TITLE_QUARTER, _settings.price_stars_quarterly, 90, False),
}


def _fmt(dt: datetime | None) -> str | None:
    return dt.strftime("%d.%m.%Y") if dt else None


def billing_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=f"⭐ Місяць — {_settings.price_stars_monthly}",
                    callback_data="buy:month",
                )
            ],
            [
                InlineKeyboardButton(
                    text=f"⭐ 3 місяці — {_settings.price_stars_quarterly}",
                    callback_data="buy:quarter",
                )
            ],
        ]
    )


async def show_billing(message: Message, user: User) -> None:
    until = _fmt(
        user.trial_ends_at
        if user.subscription_status == "trial"
        else await _current_period_end(user)
    )
    await message.answer(
        texts.billing_offer(user.subscription_status, until),
        reply_markup=billing_keyboard(),
    )


async def _current_period_end(user: User) -> datetime | None:
    async with session_scope() as session:
        return await session.scalar(
            select(Payment.period_end)
            .where(Payment.user_id == user.id, Payment.is_refunded.is_(False))
            .order_by(Payment.period_end.desc())
            .limit(1)
        )


@router.callback_query(F.data.startswith("buy:"))
async def send_invoice(callback: CallbackQuery) -> None:
    plan = callback.data.split(":", 1)[1]
    if plan not in PLANS:
        await callback.answer()
        return

    title, stars, _days, recurring = PLANS[plan]

    kwargs = {}
    if recurring:
        kwargs["subscription_period"] = MONTH_SECONDS

    await callback.message.answer_invoice(
        title=title,
        description=texts.INVOICE_DESC,
        payload=f"plan:{plan}",
        # Digital goods paid in Stars take no provider token.
        provider_token="",
        currency="XTR",
        prices=[LabeledPrice(label=title, amount=stars)],
        **kwargs,
    )
    await callback.answer()


@router.pre_checkout_query()
async def pre_checkout(query: PreCheckoutQuery) -> None:
    """
    Must answer within 10 seconds or Telegram fails the payment.

    Deliberately does no database work: there is nothing we could learn here
    that would justify risking the deadline, and a declined-by-timeout payment
    is a far worse outcome than accepting one we reconcile a moment later.
    """
    await query.answer(ok=True)


@router.message(F.successful_payment)
async def on_paid(message: Message) -> None:
    """
    Grant or extend access.

    Idempotent on telegram_payment_charge_id: Telegram sends a fresh
    successful_payment for every recurring charge, and retries are possible,
    so a repeated charge id must never extend a period twice.
    """
    payment = message.successful_payment
    plan = (payment.invoice_payload or "").removeprefix("plan:")
    _title, _stars, days, _recurring = PLANS.get(plan, PLANS["month"])
    now = datetime.now(timezone.utc)

    async with session_scope() as session:
        user = await get_user(session, message.from_user.id)
        if user is None:
            return

        existing = await session.scalar(
            select(Payment).where(
                Payment.telegram_payment_charge_id
                == payment.telegram_payment_charge_id
            )
        )
        if existing is not None:
            log.info("duplicate charge %s ignored", payment.telegram_payment_charge_id)
            return

        # Extend from the current period end when it is still in the future,
        # so paying early adds time instead of throwing it away.
        current_end = await session.scalar(
            select(Payment.period_end)
            .where(Payment.user_id == user.id, Payment.is_refunded.is_(False))
            .order_by(Payment.period_end.desc())
            .limit(1)
        )
        start = current_end if current_end and current_end > now else now
        end = start + timedelta(days=days)

        session.add(
            Payment(
                user_id=user.id,
                plan=plan,
                stars=payment.total_amount,
                period_start=start,
                period_end=end,
                telegram_payment_charge_id=payment.telegram_payment_charge_id,
            )
        )
        user.subscription_status = ACTIVE

    await message.answer(texts.payment_ok(end.strftime("%d.%m.%Y")))
    await message.answer(texts.MENU_TITLE, reply_markup=main_kb())


@router.message(Command("paysupport"))
async def paysupport(message: Message) -> None:
    """Required by Telegram's bot payment terms."""
    await message.answer(texts.PAYSUPPORT, reply_markup=main_kb())
