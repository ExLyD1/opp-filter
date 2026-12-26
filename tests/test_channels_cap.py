from datetime import timedelta

from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage

from oppfilter.alerts import push_health_alerts
from oppfilter.bot.channels import AddChannel, add_channels, subscribe_channels
from oppfilter.clock import now
from oppfilter.models import Channel
from tests.clockutil import freeze_clock
from tests.factories import make_user
from tests.fakes.telegram import FakeBot, make_message
from tests.handler_support import Recorder, patch_replies


async def test_user_can_add_many_channels(session):
    user = make_user(telegram_id=55)
    session.add(user)
    await session.flush()
    handles = [f"chan{i:03d}xx" for i in range(100)]
    result = await subscribe_channels(session, user, handles)
    assert len(result.pending) + len(result.added) == 100


async def test_21st_add_in_an_hour_is_rate_limited(session, monkeypatch):
    recorder = Recorder()
    patch_replies(monkeypatch, recorder)
    frozen = now()
    freeze_clock(monkeypatch, frozen)
    user = make_user(telegram_id=56)
    session.add(user)
    await session.commit()
    state = FSMContext(
        storage=MemoryStorage(), key=StorageKey(bot_id=1, chat_id=56, user_id=56)
    )
    handles = " ".join(f"@rate{i:03d}xx" for i in range(20))
    await state.set_state(AddChannel.waiting)
    await add_channels(make_message(56, handles), state)
    await state.set_state(AddChannel.waiting)
    await add_channels(make_message(56, "@rate021xx"), state)
    assert any("slow down" in t.lower() or "зачекай" in t.lower() for t in recorder.texts)


async def test_soft_admin_alert_fires_once(session, monkeypatch):
    monkeypatch.setenv("ADMIN_IDS", "99")
    monkeypatch.setenv("SOFT_CHANNEL_ALERT_THRESHOLD", "2")
    from oppfilter.config import get_settings
    from oppfilter.notify_admin import reset_dedup

    get_settings.cache_clear()
    reset_dedup()
    session.add_all(
        [
            Channel(tg_handle="softaaa", status="monitored"),
            Channel(tg_handle="softbbb", status="monitored"),
            Channel(tg_handle="softccc", status="monitored"),
        ]
    )
    await session.commit()
    bot = FakeBot()
    await push_health_alerts(bot)
    first = len(bot.texts)
    await push_health_alerts(bot)
    assert first >= 1
    assert len(bot.texts) == first
    get_settings.cache_clear()
    reset_dedup()
    assert timedelta(hours=1)
