"""Cancel Telegram Stars auto-renewal for a paid user."""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from oppfilter.models import Payment, User
from oppfilter.notify_admin import notify_admins

log = logging.getLogger(__name__)

CANCEL_HELP = (
    "Auto-renew could not be cancelled automatically. "
    "Open Telegram Settings → Stars → Subscriptions and cancel Oppfilter there."
)


async def latest_recurring_charge(session: AsyncSession, user: User) -> str | None:
    return await session.scalar(
        select(Payment.telegram_payment_charge_id)
        .where(
            Payment.telegram_user_id == user.telegram_id,
            Payment.is_recurring.is_(True),
        )
        .order_by(Payment.created_at.desc())
        .limit(1)
    )


async def cancel_renewal(session: AsyncSession, bot, user: User) -> bool:
    """Return True when Telegram accepted the cancellation."""
    charge_id = await latest_recurring_charge(session, user)
    if not charge_id:
        user.renewal_canceled = False
        await notify_admins(
            bot,
            f"Cancel subscription manually for user {user.telegram_id}: no recurring charge id.",
            dedup_key=f"cancel_fail:{user.id}",
        )
        try:
            await bot.send_message(user.telegram_id, CANCEL_HELP)
        except Exception:
            log.exception("could not send cancel instructions")
        return False
    try:
        await bot.edit_user_star_subscription(
            user_id=user.telegram_id,
            telegram_payment_charge_id=charge_id,
            is_canceled=True,
        )
    except Exception:
        log.exception("editUserStarSubscription failed")
        user.renewal_canceled = False
        await notify_admins(
            bot,
            f"Cancel subscription manually for user {user.telegram_id}.",
            dedup_key=f"cancel_fail:{user.id}",
        )
        try:
            await bot.send_message(user.telegram_id, CANCEL_HELP)
        except Exception:
            log.exception("could not send cancel instructions")
        return False
    user.renewal_canceled = True
    from oppfilter.analytics import track

    await track(session, user, "subscription_canceled")
    return True
