"""Factory helpers for tests. Sensible defaults; clock is injectable."""

from __future__ import annotations

from datetime import datetime, timedelta

from oppfilter.clock import now
from oppfilter.models import (
    ACTIVE,
    DEFAULT_DIGEST_HOURS,
    MONITORED,
    TRIAL,
    Channel,
    Payment,
    Post,
    PostAnalysis,
    User,
    UserChannel,
    UserProfile,
)


def make_user(
    *,
    telegram_id: int = 1001,
    status: str = TRIAL,
    paused: bool = False,
    trial_days: int = 7,
    lang: str = "uk",
    at: datetime | None = None,
    **kwargs,
) -> User:
    t = at or now()
    user = User(
        telegram_id=telegram_id,
        lang=lang,
        subscription_status=status,
        paused=paused,
        onboarded_at=t,
        trial_ends_at=(t + timedelta(days=trial_days)) if status == TRIAL else None,
        subscription_until=(t + timedelta(days=30)) if status == ACTIVE else None,
        digest_hours=list(DEFAULT_DIGEST_HOURS),
        **kwargs,
    )
    return user


def make_profile(user_id: int, **kwargs) -> UserProfile:
    defaults = {
        "user_id": user_id,
        "birth_year": 2006,
        "interest_tags": ["startups"],
        "format_preference": "any",
    }
    defaults.update(kwargs)
    return UserProfile(**defaults)


def make_channel(handle: str = "testchan", **kwargs) -> Channel:
    defaults = {
        "tg_handle": handle,
        "status": MONITORED,
        "is_shared_pack": True,
        "title": handle,
    }
    defaults.update(kwargs)
    return Channel(**defaults)


def make_post(channel_id: int, message_id: int = 1, **kwargs) -> Post:
    defaults = {
        "channel_id": channel_id,
        "tg_message_id": message_id,
        "raw_text": "Можливість для молоді",
        "posted_at": now(),
    }
    defaults.update(kwargs)
    return Post(**defaults)


def make_analysis(post_id: int, **kwargs) -> PostAnalysis:
    defaults = {
        "post_id": post_id,
        "is_opportunity": True,
        "title": "Тестова можливість",
        "topic_tags": ["startups"],
        "description_uk": "Опис",
        "model": "claude-haiku-4-5",
    }
    defaults.update(kwargs)
    return PostAnalysis(**defaults)


def make_payment(user_id: int, charge_id: str = "ch_1", **kwargs) -> Payment:
    t = now()
    defaults = {
        "user_id": user_id,
        "plan": "month",
        "stars": 199,
        "period_start": t,
        "period_end": t + timedelta(days=30),
        "telegram_payment_charge_id": charge_id,
    }
    defaults.update(kwargs)
    return Payment(**defaults)


async def persist_entitled_user(session, *, telegram_id: int = 1001, **kwargs):
    user = make_user(telegram_id=telegram_id, **kwargs)
    session.add(user)
    await session.flush()
    profile = make_profile(user.id)
    session.add(profile)
    channel = make_channel()
    session.add(channel)
    await session.flush()
    session.add(UserChannel(user_id=user.id, channel_id=channel.id))
    await session.flush()
    return user, profile, channel
