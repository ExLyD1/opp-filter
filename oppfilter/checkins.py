"""Weekly check-ins for free and paid users. Trial users are skipped."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from oppfilter.analytics import track
from oppfilter.cancel import cancel_renewal
from oppfilter.clock import now
from oppfilter.config import get_settings
from oppfilter.db import session_scope
from oppfilter.i18n import t
from oppfilter.models import ACTIVE, FREE, Checkin, Match, User
from oppfilter.notify_admin import notify_admins

log = logging.getLogger(__name__)


def _local(user: User):
    try:
        return now().astimezone(ZoneInfo(user.tz))
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        return now().astimezone(ZoneInfo("Europe/Kyiv"))


def checkin_keyboard(user: User) -> InlineKeyboardMarkup:
    lang = user.lang
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=t("CHECKIN_YES", lang), callback_data="ck:yes"),
                InlineKeyboardButton(text=t("CHECKIN_NO", lang), callback_data="ck:no"),
            ]
        ]
    )


def resume_keyboard(user: User) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=t("RESUME", user.lang), callback_data="pause:resume"
                )
            ]
        ]
    )


def admin_pause_keyboard(user: User, *, silent: bool) -> InlineKeyboardMarkup:
    resume = "Увімкнути" if silent else "Залишити на паузі"
    resume_cb = f"adm:resume:{user.id}" if silent else f"adm:keep:{user.id}"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text="Видалити", callback_data=f"adm:d:{user.id}"),
                InlineKeyboardButton(text=resume, callback_data=resume_cb),
            ]
        ]
    )


async def _recent_feedback(session, user: User) -> bool:
    cutoff = now() - timedelta(days=3)
    row = await session.scalar(
        select(Match.id).where(
            Match.user_id == user.id,
            Match.feedback.is_not(None),
            Match.matched_at >= cutoff,
        )
    )
    return row is not None


async def _send_user(bot, chat_id: int, text: str, **kwargs) -> None:
    """Send to a user, honouring TelegramRetryAfter once."""
    try:
        await bot.send_message(chat_id, text, **kwargs)
    except TelegramRetryAfter as exc:
        log.warning("check-in flood control: sleeping %ss", exc.retry_after)
        await asyncio.sleep(exc.retry_after)
        await bot.send_message(chat_id, text, **kwargs)


async def checkin_job(bot) -> int:
    settings = get_settings()
    sent = 0
    current = now()
    async with session_scope() as session:
        users = list(
            (
                await session.execute(
                    select(User)
                    .options(selectinload(User.profile))
                    .where(User.subscription_status.in_([FREE, ACTIVE]))
                )
            ).scalars()
        )
        for user in users:
            if user.paused or user.onboarded_at is None:
                continue
            if not user.is_entitled(current):
                continue
            local = _local(user)
            if local.hour < 9 or local.hour >= 21:
                continue
            if user.quiet_from is not None and user.quiet_to is not None:
                hour = local.hour
                quiet = (
                    user.quiet_from <= hour < user.quiet_to
                    if user.quiet_from <= user.quiet_to
                    else hour >= user.quiet_from or hour < user.quiet_to
                )
                if quiet:
                    continue
            if await _recent_feedback(session, user):
                continue
            open_ck = await session.scalar(
                select(Checkin).where(
                    Checkin.user_id == user.id, Checkin.resolved_at.is_(None)
                )
            )
            last_resolved = await session.scalar(
                select(Checkin.resolved_at)
                .where(Checkin.user_id == user.id, Checkin.resolved_at.is_not(None))
                .order_by(Checkin.resolved_at.desc())
                .limit(1)
            )
            anchor = last_resolved or user.onboarded_at
            if open_ck is None:
                if current - anchor < timedelta(days=settings.checkin_interval_days):
                    continue
                try:
                    await _send_user(
                        bot,
                        user.telegram_id,
                        t("CHECKIN_ASK", user.lang),
                        reply_markup=checkin_keyboard(user),
                    )
                except TelegramForbiddenError:
                    await _blocked(session, bot, user)
                    continue
                session.add(Checkin(user_id=user.id, round=1, sent_at=current))
                await track(session, user, "checkin_sent")
                sent += 1
                continue

            age = current - open_ck.sent_at
            if open_ck.round == 1 and age >= timedelta(
                days=settings.checkin_reminder_after_days
            ):
                try:
                    await _send_user(
                        bot,
                        user.telegram_id,
                        t("CHECKIN_REMINDER", user.lang),
                        reply_markup=checkin_keyboard(user),
                    )
                except TelegramForbiddenError:
                    await _blocked(session, bot, user)
                    continue
                open_ck.round = 2
                open_ck.sent_at = current
                sent += 1
                continue

            if open_ck.round == 2 and age >= timedelta(days=settings.checkin_grace_days):
                await _resolve_silent(session, bot, user, open_ck, settings)
    return sent


async def _blocked(session, bot, user: User) -> None:
    user.paused = True
    user.pause_reason = "inactive"
    await notify_admins(
        bot,
        f"User {user.telegram_id} blocked the bot; paused",
        dedup_key=f"blocked:{user.id}",
    )
    await track(session, user, "paused", reason="inactive")


async def _resolve_silent(session, bot, user: User, ck: Checkin, settings) -> None:
    ck.resolved_at = now()
    ck.outcome = "paused_silent"
    if (
        user.subscription_status == ACTIVE
        and settings.checkin_paid_behavior == "keep_until_period_end"
    ):
        await cancel_renewal(session, bot, user)
        ck.outcome = "canceled_renewal"
        await notify_admins(
            bot,
            f"Paid user {user.telegram_id} went silent; renewal canceled",
            dedup_key=f"silent:{user.id}",
        )
        return
    user.paused = True
    user.pause_reason = "inactive"
    try:
        await bot.send_message(
            user.telegram_id,
            t("PAUSED_INACTIVE", user.lang),
            reply_markup=resume_keyboard(user),
        )
    except Exception:
        log.exception("pause notice failed")
    await notify_admins(
        bot,
        f"@{user.username or user.telegram_id} went silent, paused",
        buttons=admin_pause_keyboard(user, silent=True),
        dedup_key=f"silent:{user.id}",
    )
    await track(session, user, "paused", reason="inactive")


async def answer_checkin(session, user: User, answer: str, bot=None) -> None:
    ck = await session.scalar(
        select(Checkin).where(Checkin.user_id == user.id, Checkin.resolved_at.is_(None))
    )
    if ck is None:
        return
    ck.answered_at = now()
    ck.answer = answer
    ck.resolved_at = now()
    settings = get_settings()
    await track(session, user, "checkin_answered", answer=answer)
    if answer == "yes":
        ck.outcome = "kept"
        return
    ck.outcome = "paused_no"
    if (
        user.subscription_status == ACTIVE
        and settings.checkin_paid_behavior == "keep_until_period_end"
    ):
        if bot:
            await cancel_renewal(session, bot, user)
        else:
            user.renewal_canceled = True
        ck.outcome = "canceled_renewal"
        if bot:
            await notify_admins(
                bot,
                f"Paid user {user.telegram_id} said no; renewal canceled",
                dedup_key=f"not_needed:{user.id}",
            )
        return
    user.paused = True
    user.pause_reason = "not_needed"
    if bot:
        try:
            await bot.send_message(
                user.telegram_id,
                t("PAUSED_NOT_NEEDED", user.lang),
                reply_markup=resume_keyboard(user),
            )
        except Exception:
            log.exception("pause notice failed")
        await notify_admins(
            bot,
            f"@{user.username or user.telegram_id} says they don't need the bot",
            buttons=admin_pause_keyboard(user, silent=False),
            dedup_key=f"not_needed:{user.id}",
        )
    await track(session, user, "paused", reason="not_needed")
