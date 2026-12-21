from oppfilter.bot.channels import subscribe_channels
from tests.factories import make_user


async def test_user_can_add_many_channels(session):
    user = make_user(telegram_id=55)
    session.add(user)
    await session.flush()
    handles = [f"chan{i:03d}xx" for i in range(100)]
    result = await subscribe_channels(session, user, handles)
    assert len(result.pending) + len(result.added) == 100
