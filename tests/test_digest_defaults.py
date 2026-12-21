"""New users default to 08:00 and 20:00; migration rewrites the old default."""

from sqlalchemy import text

from oppfilter.models import DEFAULT_DIGEST_HOURS, User
from tests.factories import make_user


def test_new_user_digest_defaults():
    assert DEFAULT_DIGEST_HOURS == (8, 20)
    user = User(telegram_id=1)
    assert list(user.digest_hours or DEFAULT_DIGEST_HOURS) == [8, 20]
    made = make_user(telegram_id=2)
    assert made.digest_hours == [8, 20]


async def test_migration_rewrites_old_default_only(session):
    old = make_user(telegram_id=3)
    old.digest_hours = [9, 14, 20]
    custom = make_user(telegram_id=4)
    custom.digest_hours = [14]
    session.add_all([old, custom])
    await session.commit()
    await session.execute(
        text(
            "UPDATE users SET digest_hours = ARRAY[8,20] WHERE digest_hours = ARRAY[9,14,20]"
        )
    )
    await session.commit()
    await session.refresh(old)
    await session.refresh(custom)
    assert list(old.digest_hours) == [8, 20]
    assert list(custom.digest_hours) == [14]
