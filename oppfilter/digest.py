"""
Digest assembly: the per-user half of the pipeline.

Runs hourly and picks up only the users whose local digest hour has just
arrived, so one worker serves every timezone without a per-user scheduler.

Order matters for cost. Entitlement is checked first, then the free SQL
shortlist, and only then the one paid ranker call -- so a lapsed subscriber,
or a user with nothing new, costs exactly zero.
"""

from __future__ import annotations

import logging
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from aiogram import Bot
from sqlalchemy import select
from sqlalchemy.orm import selectinload

from oppfilter import matcher, notifier, ranker
from oppfilter.clock import now
from oppfilter.db import session_scope
from oppfilter.models import User, UserProfile

log = logging.getLogger(__name__)


def _local_now(user: User) -> datetime:
    try:
        return now().astimezone(ZoneInfo(user.tz))
    except (ZoneInfoNotFoundError, ValueError, TypeError):
        return now().astimezone(ZoneInfo("Europe/Kyiv"))


async def _send_one_digest(bot: Bot, user: User, profile: UserProfile, hour: int) -> bool:
    """
    One user's digest, in its own transaction.

    Kept separate from run_digests's loop on purpose: a shared transaction
    across every user would mean one user's failure rolls back the Match rows
    already committed for users served earlier in the same pass -- but their
    cards are already on Telegram, so the next run would resend them.
    """
    async with session_scope() as session:
        db_user = await session.get(User, user.id)
        if db_user is None:
            return False
        rows = await matcher.shortlist(session, db_user, profile)
        if not rows:
            # Nothing to say. Staying silent is correct -- a daily "no
            # matches today" message trains people to mute the bot.
            from oppfilter.analytics import track_error

            await track_error(session, db_user, "digest_empty_skipped")
            return False

        ranked = await ranker.rank(session, profile, rows, lang=db_user.lang)
        if not ranked:
            return False
        if db_user.lang == "en":
            from oppfilter.translate import ensure_english

            await ensure_english(session, [row.analysis for row, _why in ranked])

        sent = await notifier.send_digest(bot, session, db_user, ranked, hour)
        if sent:
            from oppfilter.analytics import track

            first = db_user.last_digest_at is None
            db_user.last_digest_at = now()
            await track(session, db_user, "digest_sent", cards=sent)
            if first:
                await track(session, db_user, "first_digest_sent")
    return True


async def run_digests(bot: Bot) -> int:
    """
    Send digests to every user whose local digest hour is now.

    Returns the number of users served.
    """
    served = 0
    async with session_scope() as session:
        candidates = await matcher.entitled_users(session)
    for user, profile in candidates:
        if getattr(user, "bot_blocked", False):
            continue
        local = _local_now(user)
        if local.hour not in (user.digest_hours or []) or matcher.is_quiet_hour(
            user, local
        ):
            continue
        try:
            if await _send_one_digest(bot, user, profile, local.hour):
                served += 1
        except Exception:
            log.exception("digest failed for user_id=%s", user.id)

    await send_paywalls(bot)
    if served:
        log.info("run_digests: served %d user(s)", served)
    return served


async def send_paywalls(bot: Bot) -> int:
    """One paywall message per expiry event for onboarded, non-entitled users."""
    from sqlalchemy import select

    from oppfilter.models import FREE
    from oppfilter.notifier import _send

    sent = 0
    current = now()
    async with session_scope() as session:
        users = list(
            (
                await session.execute(select(User).options(selectinload(User.profile)))
            ).scalars()
        )
        for user in users:
            if user.onboarded_at is None or user.paused or user.bot_blocked:
                continue
            if user.subscription_status == FREE:
                continue
            if user.is_entitled(current):
                continue
            if user.paywall_sent_at is not None:
                continue
            from oppfilter.analytics import track
            from oppfilter.bot.billing import billing_keyboard
            from oppfilter.i18n import t

            ok = await _send(
                bot,
                user.telegram_id,
                t("PAYWALL", user.lang),
                reply_markup=billing_keyboard(user.lang),
            )
            if ok:
                await track(session, user, "paywall_shown")
                await track(session, user, "trial_ended")
            if ok:
                user.paywall_sent_at = current
                sent += 1
    return sent


async def run_backfill(bot: Bot, user_id: int, days: int) -> int:
    """
    On-demand "what did I miss in the last N days".

    Reuses the same matcher and ranker over analyses that already exist, so
    the extraction cost is zero -- persisting PostAnalysis is precisely what
    buys this. The only spend is one ranker call.
    """
    async with session_scope() as session:
        # selectinload, not a lazy `user.profile`: under async SQLAlchemy a
        # lazy relationship access outside the loading context raises
        # MissingGreenlet rather than quietly issuing a second query.
        user = await session.scalar(
            select(User).options(selectinload(User.profile)).where(User.id == user_id)
        )
        if user is None or user.profile is None:
            return 0
        if not user.is_entitled(now()):
            return 0

        rows = await matcher.shortlist(
            session, user, user.profile, since_days=days, limit=12
        )
        if not rows:
            return 0

        ranked = await ranker.rank(session, user.profile, rows)
        if not ranked:
            return 0

        user.last_backfill_at = now()
        return await notifier.send_digest(bot, session, user, ranked)
