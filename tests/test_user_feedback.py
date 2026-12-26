"""User feedback menu: forward, rate limit, admin reply, escaping."""

from __future__ import annotations

from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from sqlalchemy import select

from oppfilter.bot.admin import admin_feedback_list, ask_feedback_reply, send_feedback_reply
from oppfilter.bot.menu import show_feedback_menu, show_notifications
from oppfilter.bot.user_feedback import (
    pick_feedback_category,
    receive_feedback_text,
)
from oppfilter.config import get_settings
from oppfilter.models import FeedbackMessage, User
from tests.fakes.telegram import FakeBot, make_callback, make_message
from tests.handler_support import Recorder, patch_replies


def _state(uid: int) -> FSMContext:
    return FSMContext(
        storage=MemoryStorage(), key=StorageKey(bot_id=1, chat_id=uid, user_id=uid)
    )


async def _user(session, telegram_id: int, *, lang: str = "uk", username: str = "writer"):
    user = User(
        telegram_id=telegram_id,
        lang=lang,
        username=username,
        subscription_status="expired",
    )
    session.add(user)
    await session.commit()
    return user


def _admins(monkeypatch, ids: str = "1") -> None:
    monkeypatch.setenv("ADMIN_IDS", ids)
    get_settings.cache_clear()


async def test_feedback_forwards_escaped_html_without_entitlement(session, monkeypatch):
    recorder = Recorder()
    patch_replies(monkeypatch, recorder)
    _admins(monkeypatch)
    await _user(session, 9201)
    bot = FakeBot()
    state = _state(9201)
    await show_feedback_menu(make_message(9201, "💬 Зворотний зв'язок"))
    await pick_feedback_category(make_callback(9201, "uf:ask"), state)
    await receive_feedback_text(make_message(9201, "<b>привіт</b> & питання"), state, bot)
    assert any("Дякую" in text for text in recorder.texts)
    forwarded = [c for c in bot.calls if c.chat_id == 1]
    assert forwarded
    body = forwarded[0].text or ""
    assert "&lt;b&gt;привіт&lt;/b&gt; &amp; питання" in body
    assert "<b>привіт</b>" not in body
    assert "@writer" in body
    markup = forwarded[0].kwargs.get("reply_markup")
    labels = [btn.text for row in markup.inline_keyboard for btn in row]
    assert "↩️ Відповісти" in labels
    from oppfilter.db import session_scope

    async with session_scope() as s:
        row = await s.scalar(select(FeedbackMessage))
        assert row is not None
        assert row.category == "ask"
        assert row.text == "<b>привіт</b> & питання"
    get_settings.cache_clear()


async def test_feedback_rate_limit_five_per_day(session, monkeypatch):
    recorder = Recorder()
    patch_replies(monkeypatch, recorder)
    _admins(monkeypatch)
    await _user(session, 9202)
    bot = FakeBot()
    for i in range(5):
        state = _state(9202)
        await pick_feedback_category(make_callback(9202, "uf:idea"), state)
        await receive_feedback_text(
            make_message(9202, f"ідея {i} достатньо довга"), state, bot
        )
    recorder.texts.clear()
    state = _state(9202)
    await pick_feedback_category(make_callback(9202, "uf:bug"), state)
    assert any("5 повідомлень" in text for text in recorder.texts)
    from oppfilter.db import session_scope

    async with session_scope() as s:
        count = len(list((await s.execute(select(FeedbackMessage))).scalars()))
        assert count == 5
    get_settings.cache_clear()


async def test_admin_reply_reaches_user(session, monkeypatch):
    recorder = Recorder()
    patch_replies(monkeypatch, recorder)
    _admins(monkeypatch)
    user = await _user(session, 9203)
    session.add(FeedbackMessage(user_id=user.id, category="bug", text="зламалось"))
    await session.commit()
    from oppfilter.db import session_scope

    async with session_scope() as s:
        row = await s.scalar(select(FeedbackMessage))
        feedback_id = row.id
    bot = FakeBot()
    state = _state(1)
    await ask_feedback_reply(make_callback(1, f"uf:reply:{feedback_id}"), state)
    await send_feedback_reply(make_message(1, "вже виправили <ok>"), state, bot)
    delivered = [c for c in bot.calls if c.chat_id == 9203]
    assert delivered
    assert "Відповідь розробника" in (delivered[0].text or "")
    assert "&lt;ok&gt;" in (delivered[0].text or "")
    assert any("надіслано" in text for text in recorder.texts)
    async with session_scope() as s:
        row = await s.get(FeedbackMessage, feedback_id)
        assert row.reply_text == "вже виправили <ok>"
        assert row.replied_at is not None
    get_settings.cache_clear()


async def test_admin_feedback_view_lists_latest(session, monkeypatch):
    recorder = Recorder()
    patch_replies(monkeypatch, recorder)
    user = await _user(session, 9204, username="listed")
    session.add(FeedbackMessage(user_id=user.id, category="idea", text="додати фільтр"))
    await session.commit()
    await admin_feedback_list(make_callback(1, "adm:feedback"))
    assert any("Зворотний зв'язок" in text for text in recorder.texts)
    assert any("@listed" in text for text in recorder.texts)
    assert any("idea" in text for text in recorder.texts)


async def test_old_keyboard_still_works_after_feedback_exists(session, monkeypatch):
    recorder = Recorder()
    patch_replies(monkeypatch, recorder)
    user = User(telegram_id=9205, lang="uk")
    session.add(user)
    await session.commit()
    await show_notifications(make_message(9205, "⚙️ Сповіщення"))
    labels = recorder.keyboard_labels()
    assert "🔔 Сповіщення" in labels
    assert "💬 Зворотний зв'язок" in labels
