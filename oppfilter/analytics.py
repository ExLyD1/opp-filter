"""Cheap event tracker. Never raises. No PII beyond telegram_id."""

from __future__ import annotations

import logging
import re
from datetime import timedelta

from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession

from oppfilter.clock import now
from oppfilter.models import User, UserEvent

log = logging.getLogger(__name__)

EVENTS = (
    "start",
    "language_chosen",
    "profile_submitted",
    "profile_parsed_ok",
    "profile_parse_failed",
    "birth_asked",
    "onboarding_completed",
    "trial_started",
    "trial_ended",
    "first_digest_sent",
    "digest_sent",
    "card_feedback",
    "rating_submitted",
    "checkin_sent",
    "checkin_answered",
    "paused",
    "resumed",
    "paywall_shown",
    "invoice_opened",
    "payment_succeeded",
    "subscription_canceled",
    "grant_created",
    "grant_claimed",
    "grant_revoked",
    "user_deleted",
    "channel_added",
    "backfill_used",
    "language_changed",
    "feedback_sent",
)

_SNAKE = re.compile(r"^[a-z][a-z0-9_]*$")
PII_KEYS = frozenset({"name", "username", "cv", "bio", "phone", "text"})
RETENTION_DAYS = 400


async def track(
    session: AsyncSession | None, user: User | None, event: str, **props
) -> None:
    try:
        if session is None:
            return
        clean = {k: v for k, v in props.items() if k not in PII_KEYS and k != "telegram_id"}
        telegram_id = (
            user.telegram_id if user is not None else int(props.get("telegram_id") or 0)
        )
        session.add(
            UserEvent(
                user_id=user.id if user is not None else None,
                telegram_id=telegram_id,
                event=event,
                props=clean,
            )
        )
        await session.flush()
    except Exception:
        log.exception("analytics track failed")


def event_names_are_valid() -> bool:
    return len(EVENTS) == len(set(EVENTS)) and all(_SNAKE.match(e) for e in EVENTS)


async def purge_old_events(session: AsyncSession) -> int:
    cutoff = now() - timedelta(days=RETENTION_DAYS)
    result = await session.execute(delete(UserEvent).where(UserEvent.created_at < cutoff))
    return result.rowcount or 0


async def delete_user_events(session: AsyncSession, telegram_id: int) -> None:
    await session.execute(
        delete(UserEvent).where(
            UserEvent.telegram_id == telegram_id, UserEvent.event != "user_deleted"
        )
    )
    await track(session, None, "user_deleted", telegram_id=telegram_id)
