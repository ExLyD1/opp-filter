from oppfilter.cancel import cancel_renewal
from oppfilter.models import ACTIVE, Payment, User
from tests.factories import make_payment
from tests.fakes.telegram import FakeBot


async def test_cancel_success(session):
    user = User(telegram_id=50, subscription_status=ACTIVE)
    session.add(user)
    await session.flush()
    session.add(
        make_payment(user.id, charge_id="ch_rec", telegram_user_id=50, is_recurring=True)
    )
    await session.flush()
    bot = FakeBot()
    assert await cancel_renewal(session, bot, user) is True
    assert user.renewal_canceled is True
    assert any(c.method == "edit_user_star_subscription" for c in bot.calls)


async def test_cancel_no_charge_id(session):
    user = User(telegram_id=51, subscription_status=ACTIVE)
    session.add(user)
    await session.flush()
    bot = FakeBot()
    assert await cancel_renewal(session, bot, user) is False
    assert user.renewal_canceled is False
