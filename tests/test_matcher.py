"""
Matcher tests -- the age filter above all.

"An age-ineligible user is never notified, however good the topical fit" is a
hard product requirement, and it is enforced in SQL rather than by a model, so
it is testable exactly. These tests are the proof that it holds, including the
awkward case the spec calls out: a user whose age we do not know.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from oppfilter import matcher
from oppfilter.models import (
    ACTIVE,
    MONITORED,
    Channel,
    Match,
    Post,
    PostAnalysis,
    User,
    UserChannel,
    UserProfile,
)

NOW = datetime.now(UTC)
THIS_YEAR = NOW.year


async def _setup(
    session,
    *,
    birth_year: int | None,
    interest_tags: list[str],
    age_min: int | None = None,
    age_max: int | None = None,
    post_tags: list[str] | None = None,
    deadline: date | None = None,
    fmt: str | None = None,
    format_preference: str = "any",
):
    """One user, one channel, one analysed post. Returns (user, profile, post)."""
    user = User(
        telegram_id=1001,
        subscription_status=ACTIVE,
        subscription_until=NOW + timedelta(days=30),
        trial_ends_at=NOW + timedelta(days=30),
        onboarded_at=NOW,
    )
    session.add(user)
    await session.flush()

    profile = UserProfile(
        user_id=user.id,
        birth_year=birth_year,
        interest_tags=interest_tags,
        format_preference=format_preference,
    )
    channel = Channel(tg_handle="testchan", status=MONITORED, is_shared_pack=True)
    session.add_all([profile, channel])
    await session.flush()

    session.add(UserChannel(user_id=user.id, channel_id=channel.id))
    post = Post(
        channel_id=channel.id,
        tg_message_id=1,
        raw_text="whatever",
        posted_at=NOW - timedelta(hours=1),
    )
    session.add(post)
    await session.flush()

    session.add(
        PostAnalysis(
            post_id=post.id,
            is_opportunity=True,
            title="Тестова можливість",
            age_min=age_min,
            age_max=age_max,
            deadline=deadline,
            format=fmt,
            topic_tags=post_tags if post_tags is not None else ["startups"],
            model="test",
        )
    )
    await session.flush()
    return user, profile, post


async def test_age_below_minimum_is_excluded(session):
    """A 17-year-old must not see an 18+ opportunity, tags notwithstanding."""
    user, profile, _ = await _setup(
        session,
        birth_year=THIS_YEAR - 17,
        interest_tags=["startups"],
        age_min=18,
    )
    assert await matcher.shortlist(session, user, profile) == []


async def test_age_above_maximum_is_excluded(session):
    user, profile, _ = await _setup(
        session,
        birth_year=THIS_YEAR - 30,
        interest_tags=["startups"],
        age_max=25,
    )
    assert await matcher.shortlist(session, user, profile) == []


async def test_age_inside_range_is_included(session):
    user, profile, _ = await _setup(
        session,
        birth_year=THIS_YEAR - 20,
        interest_tags=["startups"],
        age_min=16,
        age_max=25,
    )
    assert len(await matcher.shortlist(session, user, profile)) == 1


async def test_unknown_birth_year_fails_closed(session):
    """
    No birth year + a stated age range => excluded.

    Failing closed matters: showing someone opportunities they are ineligible
    for is the exact noise this product exists to remove.
    """
    user, profile, _ = await _setup(
        session, birth_year=None, interest_tags=["startups"], age_min=16, age_max=25
    )
    assert await matcher.shortlist(session, user, profile) == []


async def test_unknown_birth_year_still_sees_age_agnostic_posts(session):
    """...but a post with no age requirement is still fair game."""
    user, profile, _ = await _setup(session, birth_year=None, interest_tags=["startups"])
    assert len(await matcher.shortlist(session, user, profile)) == 1


async def test_tag_overlap_is_required(session):
    """No shared tag, no match -- this is the whole free-matching mechanism."""
    user, profile, _ = await _setup(
        session,
        birth_year=THIS_YEAR - 20,
        interest_tags=["medicine"],
        post_tags=["startups", "hackathon"],
    )
    assert await matcher.shortlist(session, user, profile) == []


async def test_expired_deadline_is_excluded(session):
    user, profile, _ = await _setup(
        session,
        birth_year=THIS_YEAR - 20,
        interest_tags=["startups"],
        deadline=date.today() - timedelta(days=1),
    )
    assert await matcher.shortlist(session, user, profile) == []


async def test_deadline_today_still_counts(session):
    """A deadline of today has not passed yet."""
    user, profile, _ = await _setup(
        session,
        birth_year=THIS_YEAR - 20,
        interest_tags=["startups"],
        deadline=date.today(),
    )
    assert len(await matcher.shortlist(session, user, profile)) == 1


async def test_format_preference_filters_offline(session):
    user, profile, _ = await _setup(
        session,
        birth_year=THIS_YEAR - 20,
        interest_tags=["startups"],
        fmt="offline",
        format_preference="online",
    )
    assert await matcher.shortlist(session, user, profile) == []


async def test_hybrid_satisfies_any_preference(session):
    user, profile, _ = await _setup(
        session,
        birth_year=THIS_YEAR - 20,
        interest_tags=["startups"],
        fmt="hybrid",
        format_preference="online",
    )
    assert len(await matcher.shortlist(session, user, profile)) == 1


async def test_already_matched_post_is_never_resent(session):
    """
    The dedup guarantee, including across on-demand backfills.

    A backfill re-runs the same query over the same history; without this the
    user would be shown everything again.
    """
    user, profile, post = await _setup(
        session, birth_year=THIS_YEAR - 20, interest_tags=["startups"]
    )
    assert len(await matcher.shortlist(session, user, profile)) == 1

    session.add(Match(user_id=user.id, post_id=post.id, notified_at=NOW))
    await session.flush()

    assert await matcher.shortlist(session, user, profile) == []


async def test_non_opportunity_is_excluded(session):
    user, profile, _post = await _setup(
        session, birth_year=THIS_YEAR - 20, interest_tags=["startups"]
    )
    analysis = await session.get(PostAnalysis, 1)
    analysis.is_opportunity = False
    await session.flush()
    assert await matcher.shortlist(session, user, profile) == []


async def test_lapsed_user_is_not_billable(session):
    """
    An expired subscriber must never reach the ranker.

    This is what makes a lapsed user cost exactly zero per day rather than
    merely being denied delivery after we already paid to rank for them.
    """
    user, _profile, _ = await _setup(
        session, birth_year=THIS_YEAR - 20, interest_tags=["startups"]
    )
    user.subscription_status = "expired"
    user.trial_ends_at = NOW - timedelta(days=1)
    await session.flush()

    assert await matcher.entitled_users(session) == []


async def test_active_status_alone_does_not_entitle_past_paid_period(session):
    """
    subscription_status=ACTIVE must not mean "entitled forever".

    Regression: is_entitled() used to return True for ACTIVE regardless of
    how long ago the paid period actually ended.
    """
    user, _profile, _ = await _setup(
        session, birth_year=THIS_YEAR - 20, interest_tags=["startups"]
    )
    user.subscription_status = ACTIVE
    user.subscription_until = NOW - timedelta(days=1)
    await session.flush()

    assert await matcher.entitled_users(session) == []


async def test_trial_user_is_entitled_until_expiry(session):
    user, _profile, _ = await _setup(
        session, birth_year=THIS_YEAR - 20, interest_tags=["startups"]
    )
    user.subscription_status = "trial"
    user.trial_ends_at = NOW + timedelta(days=1)
    await session.flush()
    assert len(await matcher.entitled_users(session)) == 1

    user.trial_ends_at = NOW - timedelta(seconds=1)
    await session.flush()
    assert await matcher.entitled_users(session) == []


@pytest.mark.parametrize(
    "quiet_from,quiet_to,hour,expected",
    [
        (22, 8, 23, True),  # wraps midnight
        (22, 8, 3, True),
        (22, 8, 12, False),
        (9, 17, 12, True),  # same-day range
        (9, 17, 20, False),
        (None, None, 3, False),  # unset
    ],
)
def test_quiet_hours(quiet_from, quiet_to, hour, expected):
    user = User(telegram_id=1, quiet_from=quiet_from, quiet_to=quiet_to)
    at = datetime(2026, 1, 1, hour, tzinfo=UTC)
    assert matcher.is_quiet_hour(user, at) is expected
