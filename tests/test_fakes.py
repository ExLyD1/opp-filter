"""Each fake behaves as advertised."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest
from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter

from oppfilter.clock import now
from tests.factories import make_user
from tests.fakes.llm import FakeAnthropic
from tests.fakes.telegram import FakeBot, make_callback, make_message
from tests.fakes.telethon import FakeEntity, FakeMessage, FakeTelethonClient


def test_clock_returns_aware_utc():
    t = now()
    assert t.tzinfo is not None
    assert t.tzinfo.utcoffset(t) == UTC.utcoffset(t)


async def test_fake_bot_records_messages_in_order():
    bot = FakeBot()
    await bot.send_message(1, "first")
    await bot.send_message(1, "second")
    await bot.edit_message_text("edited", chat_id=1, message_id=1)
    assert bot.texts == ["first", "second"]
    assert [c.method for c in bot.calls] == [
        "send_message",
        "send_message",
        "edit_message_text",
    ]


async def test_fake_bot_retry_and_forbid():
    bot = FakeBot()
    bot.raise_retry_after_once(2)
    with pytest.raises(TelegramRetryAfter):
        await bot.send_message(1, "x")
    bot.forbid(9)
    with pytest.raises(TelegramForbiddenError):
        await bot.send_message(9, "x")


def test_update_helpers_carry_identity():
    msg = make_message(42, "/start", username="Oleh", language_code="en")
    assert msg.from_user.id == 42
    assert msg.from_user.username == "Oleh"
    cb = make_callback(42, "fb:1:up")
    assert cb.data == "fb:1:up"


async def test_fake_telethon_records_joins_and_reads():
    client = FakeTelethonClient(
        entities={"chan": FakeEntity(id=7, title="Chan", username="chan")},
        messages={"chan": [FakeMessage(id=3, text="hello")]},
    )
    await client.connect()
    assert await client.is_user_authorized()
    entity = await client.get_entity("chan")
    texts = [m.text async for m in client.iter_messages(entity)]
    assert texts == ["hello"]
    assert client.join_requests == []
    await client.disconnect()
    assert client.connect_count == 1


async def test_fake_anthropic_scripts_and_counts():
    llm = FakeAnthropic()
    llm.set_script("extract", '[{"i": 1, "op": true}]')
    resp = await llm.create(
        model="claude-haiku-4-5",
        max_tokens=100,
        system=[{"type": "text", "text": "extract posts"}],
        messages=[{"role": "user", "content": "MESSAGE 1"}],
    )
    assert "op" in resp.content[0].text
    assert len(llm.calls) == 1
    assert resp.usage.input_tokens == 100


def test_factory_user_defaults():
    user = make_user(telegram_id=55)
    assert user.telegram_id == 55
    assert user.digest_hours
