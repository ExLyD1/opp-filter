"""Table-driven is_entitled and digest ranker gating."""

from __future__ import annotations

from datetime import timedelta

import pytest

from oppfilter.clock import now
from oppfilter.models import ACTIVE, EXPIRED, FREE, TRIAL, User, UserProfile


def _with_profile(user: User, tags: list[str] | None = None) -> User:
    user.profile = UserProfile(
        user_id=user.id or 1,
        interest_tags=["startups"] if tags is None else tags,
        birth_year=2006,
    )
    return user


@pytest.mark.parametrize(
    "status,paused,onboarded,until_delta,trial_delta,expected",
    [
        (TRIAL, False, True, None, 1, True),
        (TRIAL, False, True, None, -1, False),
        (TRIAL, False, False, None, 1, False),
        (TRIAL, True, True, None, 1, False),
        (ACTIVE, False, True, 1, None, True),
        (ACTIVE, False, True, -1, None, False),
        (ACTIVE, True, True, 1, None, False),
        (FREE, False, True, None, None, True),
        (FREE, True, True, None, None, False),
        (FREE, False, False, None, None, False),
        (EXPIRED, False, True, None, None, False),
        (EXPIRED, True, True, None, None, False),
    ],
)
def test_is_entitled_table(status, paused, onboarded, until_delta, trial_delta, expected):
    t = now()
    user = User(
        telegram_id=1,
        subscription_status=status,
        paused=paused,
        onboarded_at=t if onboarded else None,
        subscription_until=(t + timedelta(days=until_delta))
        if until_delta is not None
        else None,
        trial_ends_at=(t + timedelta(days=trial_delta))
        if trial_delta is not None
        else None,
    )
    _with_profile(user)
    assert user.is_entitled(t) is expected


def test_is_entitled_requires_interest_tags():
    t = now()
    user = User(telegram_id=2, subscription_status=FREE, onboarded_at=t)
    _with_profile(user, tags=[])
    assert user.is_entitled(t) is False
    user.profile = None
    assert user.is_entitled(t) is False


async def test_digest_ranks_only_entitled_users(session, monkeypatch):
    from oppfilter import digest, ranker
    from oppfilter.clock import now as clock_now
    from oppfilter.models import UserChannel
    from tests.clockutil import freeze_clock
    from tests.factories import (
        make_analysis,
        make_channel,
        make_post,
        make_profile,
        make_user,
    )
    from tests.fakes.telegram import FakeBot

    frozen = clock_now().replace(hour=8, minute=5, second=0, microsecond=0)
    freeze_clock(monkeypatch, frozen)
    monkeypatch.setattr("oppfilter.notifier.SECONDS_BETWEEN_MESSAGES", 0)

    channel = make_channel()
    session.add(channel)
    await session.flush()
    post = make_post(channel.id, posted_at=frozen)
    session.add(post)
    await session.flush()
    session.add(make_analysis(post.id))

    specs = [
        ("trial_ok", TRIAL, False, True),
        ("free_ok", FREE, False, True),
        ("paid_ok", ACTIVE, False, True),
        ("paused", FREE, True, False),
        ("expired_trial", TRIAL, False, False),
        ("expired_paid", ACTIVE, False, False),
        ("not_onboarded", TRIAL, False, False),
        ("no_tags", FREE, False, False),
        ("expired_status", EXPIRED, False, False),
        ("paid_lapsed", ACTIVE, False, False),
    ]
    ranked_ids: list[int] = []

    async def fake_rank(sess, profile, rows, lang="uk"):
        ranked_ids.append(profile.user_id)
        from oppfilter.ranker import Ranked

        return [Ranked(row, "fits") for row in rows]

    monkeypatch.setattr(ranker, "rank", fake_rank)
    monkeypatch.setattr(digest.ranker, "rank", fake_rank)

    expected_entitled = set()
    for i, (name, status, paused, entitled) in enumerate(specs, start=1):
        user = make_user(telegram_id=1000 + i, status=status, paused=paused, at=frozen)
        user.tz = "UTC"
        user.digest_hours = [8]
        if name == "expired_trial":
            user.trial_ends_at = frozen - timedelta(days=1)
        if name in {"expired_paid", "paid_lapsed"}:
            user.subscription_until = frozen - timedelta(days=1)
        if name == "not_onboarded":
            user.onboarded_at = None
        session.add(user)
        await session.flush()
        tags = [] if name == "no_tags" else ["startups"]
        session.add(make_profile(user.id, interest_tags=tags))
        session.add(UserChannel(user_id=user.id, channel_id=channel.id))
        if entitled:
            expected_entitled.add(user.id)
    await session.commit()

    await digest.run_digests(FakeBot())
    assert set(ranked_ids) == expected_entitled
    assert len(ranked_ids) == 3
