"""Main menu keyboard, new Settings/Feedback buttons, and old labels."""

from __future__ import annotations

from oppfilter.bot.common import main_kb
from oppfilter.bot.menu import (
    BTN_FEEDBACK,
    BTN_NOTIFICATIONS,
    BTN_SETTINGS,
    OLD_BTN_HELP,
    OLD_BTN_NOTIFICATIONS,
    show_feedback_menu,
    show_help,
    show_notifications,
    show_settings,
)
from oppfilter.i18n import en, t, uk
from oppfilter.models import User, UserProfile
from tests.fakes.telegram import make_message
from tests.handler_support import Recorder, patch_replies


def _rows(lang: str) -> list[list[str]]:
    return [[button.text for button in row] for row in main_kb(lang).keyboard]


def test_keyboard_layout_uk_and_en():
    assert _rows("uk") == [
        [t("BTN_PROFILE", "uk"), t("BTN_CHANNELS", "uk")],
        [t("BTN_BACKFILL", "uk"), t("BTN_NOTIFICATIONS", "uk")],
        [t("BTN_BILLING", "uk"), t("BTN_SETTINGS", "uk")],
        [t("BTN_FEEDBACK", "uk")],
    ]
    assert _rows("en") == [
        [t("BTN_PROFILE", "en"), t("BTN_CHANNELS", "en")],
        [t("BTN_BACKFILL", "en"), t("BTN_NOTIFICATIONS", "en")],
        [t("BTN_BILLING", "en"), t("BTN_SETTINGS", "en")],
        [t("BTN_FEEDBACK", "en")],
    ]
    assert t("BTN_NOTIFICATIONS", "uk") == "🔔 Сповіщення"
    assert t("BTN_SETTINGS", "uk") == "⚙️ Налаштування"
    assert t("BTN_FEEDBACK", "uk") == "💬 Зворотний зв'язок"
    assert t("BTN_HELP", "uk") not in {b for row in _rows("uk") for b in row}


def test_old_and_new_labels_are_routed():
    assert "🔔 Сповіщення" in BTN_NOTIFICATIONS
    assert "🔔 Alerts" in BTN_NOTIFICATIONS
    assert "⚙️ Сповіщення" in OLD_BTN_NOTIFICATIONS
    assert "⚙️ Alerts" in OLD_BTN_NOTIFICATIONS
    assert "⚙️ Налаштування" in BTN_SETTINGS
    assert "⚙️ Settings" in BTN_SETTINGS
    assert "💬 Зворотний зв'язок" in BTN_FEEDBACK
    assert "💬 Feedback" in BTN_FEEDBACK
    assert "❓ Допомога" in OLD_BTN_HELP
    assert "❓ Help" in OLD_BTN_HELP
    assert uk.STRINGS["BTN_NOTIFICATIONS"] != "⚙️ Сповіщення"
    assert en.STRINGS["BTN_SETTINGS"] == "⚙️ Settings"


async def _user(session, telegram_id: int, lang: str = "uk") -> User:
    user = User(telegram_id=telegram_id, lang=lang, tz="Europe/Kyiv")
    session.add(user)
    await session.flush()
    session.add(UserProfile(user_id=user.id, interest_tags=["startups"], birth_year=2006))
    await session.commit()
    return user


async def test_new_labels_open_the_right_screens(session, monkeypatch):
    recorder = Recorder()
    patch_replies(monkeypatch, recorder)
    await _user(session, 9101)

    await show_notifications(make_message(9101, t("BTN_NOTIFICATIONS", "uk")))
    assert any("Сповіщення" in text for text in recorder.texts)
    recorder.texts.clear()
    recorder.markups.clear()

    await show_settings(make_message(9101, t("BTN_SETTINGS", "uk")))
    assert any("Налаштування" in text for text in recorder.texts)
    labels = recorder.keyboard_labels()
    assert t("SETTINGS_LANGUAGE", "uk") in labels
    assert t("SETTINGS_TZ_BTN", "uk") in labels
    assert t("SETTINGS_DELETE", "uk") in labels
    recorder.texts.clear()
    recorder.markups.clear()

    await show_feedback_menu(make_message(9101, t("BTN_FEEDBACK", "uk")))
    assert any("Зворотний зв'язок" in text for text in recorder.texts)
    labels = recorder.keyboard_labels()
    assert t("FEEDBACK_ASK", "uk") in labels
    assert t("FEEDBACK_IDEA", "uk") in labels
    assert t("FEEDBACK_BUG", "uk") in labels


async def test_old_labels_still_work_and_refresh_keyboard(session, monkeypatch):
    recorder = Recorder()
    patch_replies(monkeypatch, recorder)
    await _user(session, 9102)

    await show_notifications(make_message(9102, "⚙️ Сповіщення"))
    assert any("Сповіщення" in text for text in recorder.texts)
    labels = recorder.keyboard_labels()
    assert t("BTN_NOTIFICATIONS", "uk") in labels
    assert t("BTN_FEEDBACK", "uk") in labels
    recorder.texts.clear()
    recorder.markups.clear()

    await show_help(make_message(9102, "❓ Допомога"))
    assert any("Як це працює" in text for text in recorder.texts)
    labels = recorder.keyboard_labels()
    assert t("BTN_SETTINGS", "uk") in labels
    assert t("BTN_HELP", "uk") not in labels


async def test_english_menu_handlers(session, monkeypatch):
    recorder = Recorder()
    patch_replies(monkeypatch, recorder)
    await _user(session, 9103, lang="en")

    await show_notifications(make_message(9103, t("BTN_NOTIFICATIONS", "en")))
    assert any("Alerts" in text for text in recorder.texts)
    recorder.texts.clear()
    recorder.markups.clear()

    await show_settings(make_message(9103, t("BTN_SETTINGS", "en")))
    assert any("Settings" in text for text in recorder.texts)
    recorder.texts.clear()
    recorder.markups.clear()

    await show_feedback_menu(make_message(9103, t("BTN_FEEDBACK", "en")))
    assert any("Feedback" in text for text in recorder.texts)
    labels = recorder.keyboard_labels()
    assert t("FEEDBACK_ASK", "en") in labels
