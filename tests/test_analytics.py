from oppfilter.analytics import EVENTS, event_names_are_valid, track
from oppfilter.models import User


def test_event_names_unique_snake():
    assert event_names_are_valid()
    assert len(EVENTS) == len(set(EVENTS))


async def test_track_never_raises(session):
    user = User(telegram_id=1)
    session.add(user)
    await session.flush()
    await track(session, user, "start")
    await track(None, None, "start", telegram_id=1)

    class Boom:
        def add(self, *_a, **_k):
            raise RuntimeError("db down")

        async def flush(self):
            raise RuntimeError("db down")

    await track(Boom(), user, "start")  # type: ignore[arg-type]
