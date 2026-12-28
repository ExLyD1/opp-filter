"""Fatal Telegram session errors pause collection and notify admins."""

from __future__ import annotations

from datetime import timedelta

import pytest
from telethon.errors import (
    AuthKeyDuplicatedError,
    AuthKeyUnregisteredError,
    SessionRevokedError,
    UserDeactivatedBanError,
    UserDeactivatedError,
)

from oppfilter import collector
from oppfilter.session_guard import collection_paused, pause_notice, scrub_error_message
from oppfilter.worker import _fail_ticks, _safe
from tests.fakes.telegram import FakeBot
from tests.fakes.telethon import FakeTelethonClient

FATAL_CASES = [
    AuthKeyDuplicatedError,
    AuthKeyUnregisteredError,
    SessionRevokedError,
    UserDeactivatedError,
    UserDeactivatedBanError,
]


def _fatal(cls):
    return cls(request=None)


@pytest.mark.parametrize("error_cls", FATAL_CASES)
async def test_fatal_session_error_pauses_and_notifies(session, monkeypatch, error_cls):
    from oppfilter.config import get_settings
    from oppfilter.notify_admin import reset_dedup

    reset_dedup()
    monkeypatch.setenv("ADMIN_IDS", "42")
    get_settings.cache_clear()
    bot = FakeBot()
    client = FakeTelethonClient(connect_error=_fatal(error_cls))
    stored = await collector.run_collection(client=client, bot=bot)
    assert stored == 0
    paused, reason = await collection_paused()
    assert paused is True
    assert reason == error_cls.__name__
    assert client.disconnect_count >= 1
    assert len(bot.texts) == 1
    text = bot.texts[0]
    assert "Збір зупинено" in text
    assert "python -m scripts.login" in text
    assert "TG_SESSION_STRING" in text
    if error_cls is AuthKeyDuplicatedError:
        assert "двох місць" in text

    # Paused: do not touch Telegram again, and do not spam admins.
    client2 = FakeTelethonClient()
    await collector.run_collection(client=client2, bot=bot)
    assert client2.connect_count == 0
    assert len(bot.texts) == 1
    get_settings.cache_clear()
    reset_dedup()


async def test_pause_notice_repeats_after_a_day(session, monkeypatch):
    from oppfilter.clock import now
    from oppfilter.config import get_settings
    from oppfilter.notify_admin import reset_dedup
    from oppfilter.session_guard import pause_collection

    reset_dedup()
    monkeypatch.setenv("ADMIN_IDS", "7")
    get_settings.cache_clear()
    await pause_collection("AuthKeyDuplicatedError")
    bot = FakeBot()
    await collector.run_collection(client=FakeTelethonClient(), bot=bot)
    assert len(bot.texts) == 1

    from oppfilter import notify_admin

    notify_admin._last_sent["session_paused:AuthKeyDuplicatedError"] = now() - timedelta(
        hours=25
    )
    await collector.run_collection(client=FakeTelethonClient(), bot=bot)
    assert len(bot.texts) == 2
    get_settings.cache_clear()
    reset_dedup()


async def test_job_failure_alert_includes_class_and_count(monkeypatch):
    from oppfilter.config import get_settings
    from oppfilter.notify_admin import reset_dedup
    from oppfilter.worker import bot_holder

    reset_dedup()
    monkeypatch.setenv("ADMIN_IDS", "9")
    get_settings.cache_clear()
    bot = FakeBot()
    bot_holder["bot"] = bot
    _fail_ticks.clear()

    async def boom():
        raise RuntimeError("collect exploded with token 123456:ABCDEFGHIJKLMNOPQRSTUV")

    for _ in range(3):
        await _safe("collect", boom)
    assert bot.texts
    alert = bot.texts[-1]
    assert "RuntimeError" in alert
    assert "3 ticks" in alert
    assert "123456:ABCDEFGHIJKLMNOPQRSTUV" not in alert
    get_settings.cache_clear()
    reset_dedup()


def test_scrub_error_message_hides_secrets_and_truncates():
    err = RuntimeError("bad 123456:ABCDEFGHIJKLMNOPQRSTUV " + ("x" * 300))
    text = scrub_error_message(err)
    assert "123456:ABCDEFGHIJKLMNOPQRSTUV" not in text
    assert len(text) <= 160


def test_pause_notice_is_ukrainian_plain_language():
    text = pause_notice("AuthKeyDuplicatedError")
    assert "двох місць" in text
    assert "scripts.session_tools to-string" in text
