from datetime import timedelta

from sqlalchemy import select

from oppfilter.admin_stats import funnel_counts
from oppfilter.analytics import EVENTS, delete_user_events, purge_old_events, track
from oppfilter.clock import now
from oppfilter.models import User, UserEvent


def test_funnel_event_names_present():
    for name in (
        "start",
        "profile_submitted",
        "onboarding_completed",
        "first_digest_sent",
        "trial_ended",
        "payment_succeeded",
    ):
        assert name in EVENTS


async def test_funnel_counts(session):
    user = User(telegram_id=77)
    session.add(user)
    await session.flush()
    await track(session, user, "start")
    await track(session, user, "profile_submitted", kind="text")
    await track(session, user, "onboarding_completed")
    data = await funnel_counts(session)
    assert data["counts"]["start"] == 1
    assert data["counts"]["onboarding_completed"] == 1
    assert data["counts"]["payment_succeeded"] == 0


async def test_seeded_funnel_exact_counts_and_conversion(session):
    # 10 start, 8 profile, 6 onboarded, 4 first digest, 3 trial ended, 2 paid
    plan = [
        (10, "start"),
        (8, "profile_submitted"),
        (6, "onboarding_completed"),
        (4, "first_digest_sent"),
        (3, "trial_ended"),
        (2, "payment_succeeded"),
    ]
    users = []
    for i in range(10):
        user = User(telegram_id=3000 + i)
        session.add(user)
        users.append(user)
    await session.flush()
    for count, event in plan:
        for user in users[:count]:
            props = {"first": True} if event == "payment_succeeded" else {}
            await track(session, user, event, **props)
    data = await funnel_counts(session)
    assert data["counts"] == {
        "start": 10,
        "profile_submitted": 8,
        "onboarding_completed": 6,
        "first_digest_sent": 4,
        "trial_ended": 3,
        "payment_succeeded": 2,
    }
    assert data["conversions"]["start"] == 100.0
    assert data["conversions"]["profile_submitted"] == 80.0
    assert data["conversions"]["onboarding_completed"] == 75.0
    assert data["conversions"]["first_digest_sent"] == 66.7
    assert data["conversions"]["trial_ended"] == 75.0
    assert data["conversions"]["payment_succeeded"] == 66.7


async def test_retention_and_delete_me_cleanup(session):
    user = User(telegram_id=88)
    session.add(user)
    await session.flush()
    await track(session, user, "start")
    old = UserEvent(
        user_id=user.id,
        telegram_id=88,
        event="start",
        props={},
        created_at=now() - timedelta(days=401),
    )
    session.add(old)
    await session.flush()
    deleted = await purge_old_events(session)
    assert deleted >= 1
    await delete_user_events(session, 88)
    rows = list((await session.execute(select(UserEvent))).scalars())
    assert all(r.event == "user_deleted" for r in rows)
    assert any(r.telegram_id == 88 for r in rows)
