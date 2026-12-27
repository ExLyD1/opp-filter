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
    "profile_failed",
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
    "payment_failed",
    "subscription_canceled",
    "grant_created",
    "grant_claimed",
    "grant_revoked",
    "user_deleted",
    "channel_added",
    "backfill_used",
    "backfill_empty",
    "digest_empty_skipped",
    "language_changed",
    "feedback_sent",
    "cv_unreadable",
    "cv_not_pdf",
    "cv_too_big",
    "not_entitled_shown",
    "rate_limited",
    "handler_error",
    "bot_blocked",
    "bot_unblocked",
    "settings_changed",
)

ERROR_EVENTS = frozenset(
    {
        "profile_failed",
        "profile_parse_failed",
        "cv_unreadable",
        "cv_not_pdf",
        "cv_too_big",
        "paywall_shown",
        "not_entitled_shown",
        "rate_limited",
        "payment_failed",
        "backfill_empty",
        "digest_empty_skipped",
        "handler_error",
        "bot_blocked",
    }
)

_SNAKE = re.compile(r"^[a-z][a-z0-9_]*$")
PII_KEYS = frozenset(
    {
        "name",
        "username",
        "cv",
        "bio",
        "phone",
        "text",
        "message",
        "profile",
        "raw",
        "caption",
        "reply",
    }
)
RETENTION_DAYS = 400
MAX_PROP_LEN = 200
_SAFE_PROP = re.compile(r"^[A-Za-z0-9_.:@+-]{0,200}$")


def sanitize_props(props: dict) -> dict:
    clean: dict = {}
    for key, value in props.items():
        if key in PII_KEYS or key == "telegram_id":
            continue
        if isinstance(value, bool | int | float) or value is None:
            clean[key] = value
        elif isinstance(value, str):
            if len(value) > MAX_PROP_LEN:
                continue
            if not _SAFE_PROP.match(value):
                continue
            clean[key] = value
        else:
            text = str(value)
            if len(text) > MAX_PROP_LEN or not _SAFE_PROP.match(text):
                continue
            clean[key] = text
    return clean


async def track(
    session: AsyncSession | None, user: User | None, event: str, **props
) -> None:
    try:
        if session is None:
            return
        clean = sanitize_props(props)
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


async def track_error(
    session: AsyncSession | None, user: User | None, code: str, **props
) -> None:
    await track(session, user, code, **props)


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
