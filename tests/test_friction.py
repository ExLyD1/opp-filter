"""Friction analytics: error events, middleware, blocked users, privacy."""

from __future__ import annotations

from types import SimpleNamespace

from sqlalchemy import select

from oppfilter.analytics import ERROR_EVENTS, sanitize_props, track, track_error
from oppfilter.bot.errors import on_handler_error
from oppfilter.bot.membership import on_my_chat_member
from oppfilter.bot.menu import backfill_menu
from oppfilter.bot.onboarding import _download_pdf
from oppfilter.digest import run_digests
from oppfilter.models import FREE, User, UserEvent, UserProfile
from tests.clockutil import freeze_clock
from tests.factories import make_user
from tests.fakes.telegram import FakeBot, make_message
from tests.handler_support import Recorder, patch_replies


async def _events(session, name: str) -> list[UserEvent]:
    from oppfilter.db import session_scope

    async with session_scope() as s:
        return list(
            (await s.execute(select(UserEvent).where(UserEvent.event == name))).scalars()
        )


async def test_track_error_records_code_without_user_text(session):
    user = User(telegram_id=9501, lang="uk")
    session.add(user)
    await session.flush()
    secret = "мій секретний текст профілю який не можна зберігати"
    await track_error(session, user, "profile_failed", reason="unparseable", text=secret)
    await session.commit()
    rows = await _events(session, "profile_failed")
    assert len(rows) == 1
    props = rows[0].props or {}
    assert props.get("reason") == "unparseable"
    blob = str(props)
    assert secret not in blob
    for value in props.values():
        assert len(str(value)) <= 200


def test_sanitize_drops_long_and_free_text():
    long = "x" * 201
    clean = sanitize_props(
        {"reason": "unparseable", "note": long, "text": "hello world", "count": 3}
    )
    assert clean == {"reason": "unparseable", "count": 3}


async def test_cv_not_pdf_is_tracked(session, monkeypatch):
    recorder = Recorder()
    patch_replies(monkeypatch, recorder)
    user = User(telegram_id=9502, lang="uk")
    session.add(user)
    await session.commit()

    async def capture(text, **kwargs):
        recorder.add(text, kwargs.get("reply_markup"))

    msg = SimpleNamespace(
        document=SimpleNamespace(
            mime_type="image/png", file_name="cv.png", file_size=10, file_id="f"
        ),
        answer=capture,
        from_user=SimpleNamespace(id=9502),
    )
    assert await _download_pdf(FakeBot(), msg, "uk") is None
    assert await _events(session, "cv_not_pdf")


async def test_not_entitled_backfill_is_tracked(session, monkeypatch):
    recorder = Recorder()
    patch_replies(monkeypatch, recorder)
    user = User(telegram_id=9503, lang="uk", subscription_status="expired")
    session.add(user)
    await session.flush()
    session.add(UserProfile(user_id=user.id, interest_tags=["startups"], birth_year=2006))
    await session.commit()
    await backfill_menu(make_message(9503, "🔎 Що я пропустив"))
    assert await _events(session, "not_entitled_shown")


async def test_middleware_answers_user_and_records_handler_error(session, monkeypatch):
    recorder = Recorder()
    patch_replies(monkeypatch, recorder)
    user = User(telegram_id=9504, lang="uk")
    session.add(user)
    await session.commit()

    message = make_message(9504, "hello")
    update = SimpleNamespace(
        message=message,
        callback_query=None,
        my_chat_member=None,
        event_from_user=message.from_user,
    )
    event = SimpleNamespace(exception=RuntimeError("boom with user text"), update=update)
    handled = await on_handler_error(event)
    assert handled is True
    assert any("пішло не так" in text for text in recorder.texts)
    rows = await _events(session, "handler_error")
    assert rows
    props = rows[0].props or {}
    assert props.get("exc_class") == "RuntimeError"
    assert "boom" not in str(props)
    assert "hello" not in str(props)


async def test_blocked_user_is_skipped_by_digest(session, monkeypatch):
    from datetime import UTC, datetime

    freeze_clock(monkeypatch, datetime(2026, 12, 26, 6, 0, tzinfo=UTC))
    user = make_user(telegram_id=9505, status=FREE)
    user.tz = "UTC"
    user.digest_hours = [6]
    user.bot_blocked = True
    session.add(user)
    await session.flush()
    session.add(UserProfile(user_id=user.id, interest_tags=["startups"], birth_year=2006))
    await session.commit()
    bot = FakeBot()
    served = await run_digests(bot)
    assert served == 0
    assert bot.texts == []


async def test_my_chat_member_marks_blocked_and_unblocked(session):
    user = User(telegram_id=9506, lang="uk")
    session.add(user)
    await session.commit()

    blocked = SimpleNamespace(
        chat=SimpleNamespace(type="private", id=9506),
        from_user=SimpleNamespace(id=9506),
        old_chat_member=SimpleNamespace(status="member"),
        new_chat_member=SimpleNamespace(status="kicked"),
    )
    await on_my_chat_member(blocked)
    from oppfilter.db import session_scope

    async with session_scope() as s:
        row = await s.scalar(select(User).where(User.telegram_id == 9506))
        assert row.bot_blocked is True
    assert await _events(session, "bot_blocked")

    opened = SimpleNamespace(
        chat=SimpleNamespace(type="private", id=9506),
        from_user=SimpleNamespace(id=9506),
        old_chat_member=SimpleNamespace(status="kicked"),
        new_chat_member=SimpleNamespace(status="member"),
    )
    await on_my_chat_member(opened)
    async with session_scope() as s:
        row = await s.scalar(select(User).where(User.telegram_id == 9506))
        assert row.bot_blocked is False
    assert await _events(session, "bot_unblocked")


async def test_admin_delete_removes_user_events(session):
    from oppfilter.bot.admin import hard_delete_user

    user = User(telegram_id=9507, lang="uk")
    session.add(user)
    await session.flush()
    await track(session, user, "start")
    await session.commit()
    await hard_delete_user(session, user)
    await session.commit()
    leftover = list(
        (
            await session.execute(
                select(UserEvent).where(
                    UserEvent.telegram_id == 9507, UserEvent.event != "user_deleted"
                )
            )
        ).scalars()
    )
    assert leftover == []


def test_error_event_names_are_registered():
    from oppfilter.analytics import EVENTS

    for name in ERROR_EVENTS:
        assert name in EVENTS


async def test_sentry_does_nothing_without_dsn(monkeypatch):
    from oppfilter.config import get_settings
    from oppfilter.sentry_setup import init_sentry

    monkeypatch.delenv("SENTRY_DSN", raising=False)
    get_settings.cache_clear()
    init_sentry()
    get_settings.cache_clear()
