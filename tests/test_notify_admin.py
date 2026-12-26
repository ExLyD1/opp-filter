from datetime import timedelta

from oppfilter.notify_admin import notify_admins, reset_dedup
from tests.fakes.telegram import FakeBot


async def test_notify_admins_sends_and_dedups(monkeypatch):
    reset_dedup()
    monkeypatch.setenv("ADMIN_IDS", "11,22")
    from oppfilter.config import get_settings

    get_settings.cache_clear()
    bot = FakeBot()
    assert await notify_admins(bot, "hello", dedup_key="x") == 2
    assert await notify_admins(bot, "hello", dedup_key="x") == 0
    reset_dedup()
    get_settings.cache_clear()


async def test_notify_swallows_one_admin_error(monkeypatch):
    reset_dedup()
    monkeypatch.setenv("ADMIN_IDS", "11")
    from oppfilter.config import get_settings

    get_settings.cache_clear()
    bot = FakeBot()
    bot.forbid(11)
    assert await notify_admins(bot, "hello") == 0
    get_settings.cache_clear()
