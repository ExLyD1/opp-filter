from oppfilter.admin_stats import funnel_counts
from oppfilter.analytics import EVENTS, track
from oppfilter.models import User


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
