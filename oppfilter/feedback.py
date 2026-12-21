"""Periodic 1-5 rating form."""

from __future__ import annotations

from datetime import timedelta

from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy import func, select

from oppfilter.analytics import track
from oppfilter.clock import now
from oppfilter.config import get_settings
from oppfilter.db import session_scope
from oppfilter.i18n import t
from oppfilter.models import Checkin, FeedbackForm, Match, User
from oppfilter.notify_admin import notify_admins


def stars_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(text=str(n), callback_data=f"rate:{n}")
                for n in range(1, 6)
            ]
        ]
    )


def skip_keyboard(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=t("FORM_SKIP", lang), callback_data="rate:skip")]
        ]
    )


async def form_job(bot) -> int:
    settings = get_settings()
    sent = 0
    current = now()
    async with session_scope() as session:
        from sqlalchemy.orm import selectinload

        users = list(
            (
                await session.execute(select(User).options(selectinload(User.profile)))
            ).scalars()
        )
        for user in users:
            if not user.is_entitled(current) or user.onboarded_at is None:
                continue
            open_form = await session.scalar(
                select(FeedbackForm).where(
                    FeedbackForm.user_id == user.id, FeedbackForm.answered_at.is_(None)
                )
            )
            if open_form is not None:
                continue
            last = await session.scalar(
                select(FeedbackForm.sent_at)
                .where(FeedbackForm.user_id == user.id)
                .order_by(FeedbackForm.sent_at.desc())
                .limit(1)
            )
            anchor = last or user.onboarded_at
            if current - anchor < timedelta(days=settings.feedback_form_interval_days):
                continue
            open_ck = await session.scalar(
                select(Checkin).where(
                    Checkin.user_id == user.id, Checkin.resolved_at.is_(None)
                )
            )
            recent_ck = await session.scalar(
                select(Checkin.id).where(
                    Checkin.user_id == user.id,
                    Checkin.sent_at >= current - timedelta(hours=24),
                )
            )
            if open_ck is not None or recent_ck is not None:
                continue
            cards = (
                await session.scalar(
                    select(func.count(Match.id)).where(Match.user_id == user.id)
                )
                or 0
            )
            applied = (
                await session.scalar(
                    select(func.count(Match.id)).where(
                        Match.user_id == user.id, Match.applied_at.is_not(None)
                    )
                )
                or 0
            )
            text = (
                t("FORM_ASK", user.lang)
                + "\n"
                + t("FORM_SUMMARY", user.lang, cards=cards, applied=applied)
            )
            await bot.send_message(user.telegram_id, text, reply_markup=stars_keyboard())
            session.add(FeedbackForm(user_id=user.id, sent_at=current))
            sent += 1
    return sent


async def save_rating(session, user: User, rating: int, bot=None) -> FeedbackForm | None:
    form = await session.scalar(
        select(FeedbackForm).where(
            FeedbackForm.user_id == user.id, FeedbackForm.answered_at.is_(None)
        )
    )
    if form is None:
        return None
    if now() - form.sent_at > timedelta(days=7):
        return None
    form.rating = rating
    await track(session, user, "rating_submitted", stars=rating)
    return form


async def save_comment(session, user: User, comment: str | None, bot=None) -> None:
    form = await session.scalar(
        select(FeedbackForm)
        .where(FeedbackForm.user_id == user.id, FeedbackForm.rating.is_not(None))
        .order_by(FeedbackForm.sent_at.desc())
        .limit(1)
    )
    if form is None:
        return
    if comment:
        form.comment = comment[:1000]
    form.answered_at = now()
    if bot and form.rating is not None and form.rating <= 2 and form.comment:
        await notify_admins(
            bot,
            f"Low rating {form.rating} from {user.telegram_id}: {form.comment[:160]}",
            dedup_key=f"lowrate:{user.id}",
        )
