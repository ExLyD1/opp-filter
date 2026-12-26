"""
Matching: shortlist a user's candidate posts. Pure SQL, zero AI cost.

This stage absorbs the work that made the prototype expensive. In the old
design, 39% of all Claude verdicts were `not_eligible` -- per-user judgements
paid for at LLM prices. Here that same filtering is a WHERE clause, so it
costs nothing and scales to any number of users.

The hard rule, from the spec: **an age-ineligible user is never notified**, no
matter how good the topical fit. That is enforced here, deterministically, and
it fails closed -- a user whose birth year we do not know is excluded from
every post that states an age requirement rather than being shown it anyway.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

from sqlalchemy import and_, exists, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from oppfilter.clock import now as clock_now
from oppfilter.config import get_settings
from oppfilter.models import (
    SUBSCRIBED,
    Candidate,
    Channel,
    Match,
    Post,
    PostAnalysis,
    User,
    UserChannel,
    UserProfile,
)

log = logging.getLogger(__name__)
_settings = get_settings()


async def shortlist(
    session: AsyncSession,
    user: User,
    profile: UserProfile,
    *,
    since_days: int = 2,
    limit: int | None = None,
) -> list[Candidate]:
    """
    Candidate posts for one user, newest first.

    `since_days` defaults to a 2-day window so a daily digest tolerates one
    missed run without gaps. The on-demand backfill passes 7 or 14.
    """
    limit = limit or _settings.shortlist_size
    current = clock_now()
    today = current.date()
    cutoff = current - timedelta(days=since_days)
    age_range = profile.age_range_on(today)

    # the hard age gate
    if age_range is None:
        # No birth date/year at all: only posts that state no age requirement.
        age_ok = and_(PostAnalysis.age_min.is_(None), PostAnalysis.age_max.is_(None))
    else:
        # A range, not a point, when only birth_year is known -- the post's
        # bounds must hold for the whole range or the ambiguous end is let
        # through, which is exactly what "fails closed" rules out.
        age_lo, age_hi = age_range
        age_ok = and_(
            or_(PostAnalysis.age_min.is_(None), PostAnalysis.age_min <= age_lo),
            or_(PostAnalysis.age_max.is_(None), PostAnalysis.age_max >= age_hi),
        )

    # format preference
    if profile.format_preference == "any":
        format_ok = True
    else:
        # Hybrid satisfies both preferences; an unstated format is not a
        # reason to hide something.
        format_ok = or_(
            PostAnalysis.format.is_(None),
            PostAnalysis.format == "hybrid",
            PostAnalysis.format == profile.format_preference,
        )

    already_matched = exists().where(
        and_(Match.user_id == user.id, Match.post_id == Post.id)
    )

    stmt = (
        select(Post, PostAnalysis, Channel)
        .join(PostAnalysis, PostAnalysis.post_id == Post.id)
        .join(Channel, Channel.id == Post.channel_id)
        .join(
            UserChannel,
            and_(
                UserChannel.channel_id == Post.channel_id,
                UserChannel.user_id == user.id,
                UserChannel.status == SUBSCRIBED,
            ),
        )
        .where(
            PostAnalysis.is_opportunity.is_(True),
            # Expired opportunities are re-checked every day, not just at
            # extraction time: a deadline three months out is valid today and
            # stale later.
            or_(PostAnalysis.deadline.is_(None), PostAnalysis.deadline >= today),
            # Tag overlap. This is the whole reason matching is free -- both
            # sides speak the same fixed vocabulary, so it is an array
            # intersection rather than a judgement call.
            PostAnalysis.topic_tags.overlap(profile.interest_tags or []),
            age_ok,
            format_ok,
            Post.posted_at >= cutoff,
            ~already_matched,
        )
        .order_by(Post.posted_at.desc())
        .limit(limit)
    )

    return [Candidate(*row) for row in (await session.execute(stmt)).all()]


async def entitled_users(session: AsyncSession) -> list[tuple[User, UserProfile]]:
    """
    Users we may spend money on right now.

    A lapsed user is skipped here, before the ranker runs, so an expired
    subscription costs exactly nothing per day. Their channels and profile
    stay intact -- resubscribing is a status flip, not a re-onboarding.
    """
    from oppfilter.clock import now as clock_now

    current = clock_now()
    rows = await session.execute(
        select(User, UserProfile)
        .join(UserProfile, UserProfile.user_id == User.id)
        .where(User.paused.is_(False))
    )
    entitled = []
    for user, profile in rows:
        user.profile = profile
        if user.is_entitled(current):
            entitled.append((user, profile))
    return entitled


def is_quiet_hour(user: User, at: datetime) -> bool:
    """Whether `at` (already in the user's tz) falls inside their quiet hours."""
    if user.quiet_from is None or user.quiet_to is None:
        return False
    hour = at.hour
    if user.quiet_from <= user.quiet_to:
        return user.quiet_from <= hour < user.quiet_to
    # Wraps midnight, e.g. 22:00 -> 08:00.
    return hour >= user.quiet_from or hour < user.quiet_to
