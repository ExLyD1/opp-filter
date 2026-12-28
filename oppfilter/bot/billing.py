"""
Billing via Telegram Stars. Monthly recurring only.

Bot API 10.5 documents `subscription_period` on `createInvoiceLink`, not on
`sendInvoice`. Recurring monthly invoices therefore use createInvoiceLink and
an inline URL button.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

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
from sqlalchemy.dialects.postgresql import insert as pg_insert

from oppfilter import texts
from oppfilter.analytics import track
from oppfilter.bot.common import get_user, main_kb, user_lang
from oppfilter.clock import now
from oppfilter.config import get_settings
from oppfilter.db import session_scope
from oppfilter.i18n import t
from oppfilter.models import ACTIVE, EXPIRED, FREE, Payment, User
from oppfilter.notify_admin import notify_admins

log = logging.getLogger(__name__)
router = Router()
_settings = get_settings()

MONTH_SECONDS = 2592000

PLANS = {
    "month": ("INVOICE_TITLE_MONTH", _settings.price_stars_monthly, 30, True),
}


def _fmt(dt: datetime | None) -> str | None:
    return dt.strftime("%d.%m.%Y") if dt else None


def billing_keyboard(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=t("BILLING_MONTH_BTN", lang, stars=_settings.price_stars_monthly),
                    callback_data="buy:month",
                )
            ],
        ]
    )


async def show_billing(message: Message, user: User) -> None:
    current = now()
    if user.subscription_status == FREE:
        await message.answer(t("BILLING_FREE", user.lang))
        return
    if user.subscription_status == "trial":
        status, until = "trial", user.trial_ends_at
    elif user.subscription_status == ACTIVE and (
        user.subscription_until is None or user.subscription_until <= current
    ):
        status, until = EXPIRED, None
    else:
        status, until = user.subscription_status, user.subscription_until

    await message.answer(
        texts.billing_offer(status, _fmt(until), user.lang),
        reply_markup=billing_keyboard(user.lang),
    )


@router.callback_query(F.data.startswith("buy:"))
async def send_invoice(callback: CallbackQuery) -> None:
    plan = callback.data.split(":", 1)[1]
    if plan not in PLANS:
        await callback.answer()
        return

    async with session_scope() as session:
        user = await get_user(session, callback.from_user.id)
        lang = user.lang if user is not None else "uk"
        if user is not None:
            await track(session, user, "invoice_opened")

    _title_key, stars, _days, recurring = PLANS[plan]
    title = t(_title_key, lang)
    bot = callback.bot
    try:
        link = await bot.create_invoice_link(
            title=title,
            description=t("INVOICE_DESC", lang),
            payload=f"plan:{plan}",
            provider_token="",
            currency="XTR",
            prices=[LabeledPrice(label=title, amount=stars)],
            subscription_period=MONTH_SECONDS if recurring else None,
        )
    except Exception:
        async with session_scope() as session:
            user = await get_user(session, callback.from_user.id)
            from oppfilter.analytics import track_error

            await track_error(session, user, "payment_failed", reason="invoice")
        await callback.answer()
        return
    await callback.message.answer(
        t("INVOICE_DESC", lang),
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [InlineKeyboardButton(text=f"⭐ {stars}", url=link)],
            ]
        ),
    )
    await callback.answer()


@router.pre_checkout_query()
async def pre_checkout(query: PreCheckoutQuery) -> None:
    await query.answer(ok=True)


def apply_successful_payment(
    user: User, payment, *, current: datetime | None = None
) -> tuple[datetime, datetime, bool]:
    """Return (start, end, is_first). Does not persist."""
    current = current or now()
    days = 30
    expiration = getattr(payment, "subscription_expiration_date", None)
    if expiration:
        if isinstance(expiration, datetime):
            end = expiration if expiration.tzinfo else expiration.replace(tzinfo=UTC)
        else:
            end = datetime.fromtimestamp(int(expiration), tz=UTC)
        start = current
    else:
        current_end = user.subscription_until
        start = current_end if current_end and current_end > current else current
        end = start + timedelta(days=days)
    is_first = not bool(getattr(payment, "is_recurring", False)) or bool(
        getattr(payment, "is_first_recurring", False)
    )
    return start, end, is_first


@router.message(F.successful_payment)
async def on_paid(message: Message) -> None:
    payment = message.successful_payment
    plan = (payment.invoice_payload or "").removeprefix("plan:")
    if plan not in PLANS:
        plan = "month"
    current = now()

    async with session_scope() as session:
        user = await get_user(session, message.from_user.id)
        if user is None:
            return

        start, end, is_first = apply_successful_payment(user, payment, current=current)
        result = await session.execute(
            pg_insert(Payment)
            .values(
                user_id=user.id,
                telegram_user_id=user.telegram_id,
                plan=plan,
                stars=payment.total_amount,
                period_start=start,
                period_end=end,
                telegram_payment_charge_id=payment.telegram_payment_charge_id,
                is_recurring=bool(getattr(payment, "is_recurring", False)),
                expires_at=end,
            )
            .on_conflict_do_nothing(index_elements=["telegram_payment_charge_id"])
            .returning(Payment.id)
        )
        lang = user.lang
        if result.first() is None:
            log.info("duplicate charge %s ignored", payment.telegram_payment_charge_id)
            await message.answer(
                texts.payment_ok(_fmt(user.subscription_until) or "", lang)
            )
            return

        if user.subscription_status != FREE:
            user.subscription_status = ACTIVE
        user.subscription_until = end
        user.paywall_sent_at = None
        user.renewal_canceled = False
        first_payment = is_first
        await track(session, user, "payment_succeeded", first=first_payment)

    await message.answer(texts.payment_ok(end.strftime("%d.%m.%Y"), lang))
    await message.answer(t("MENU_TITLE", lang), reply_markup=main_kb(lang))
    if first_payment:
        await notify_admins(
            message.bot,
            f"New payment from user {message.from_user.id}",
            dedup_key=f"pay:{payment.telegram_payment_charge_id}",
        )


@router.message(Command("paysupport"))
async def paysupport(message: Message) -> None:
    lang = await user_lang(message.from_user.id)
    await message.answer(t("PAYSUPPORT", lang), reply_markup=main_kb(lang))
