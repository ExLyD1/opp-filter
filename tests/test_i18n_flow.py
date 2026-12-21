"""English onboarding produces no Ukrainian UI; language switch resends keyboard."""

from __future__ import annotations

import re

from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage

from oppfilter.bot.menu import language_menu
from oppfilter.bot.onboarding import choose_language, receive_bio, start
from oppfilter.i18n import uk
from oppfilter.models import Channel
from tests.fakes.telegram import make_callback, make_message
from tests.handler_support import Recorder, patch_replies

CYR = re.compile(r"[А-Яа-яЇїІіЄєҐґ]")
ALLOWED = ("Можливості", "Українська")


def _state(uid: int) -> FSMContext:
    return FSMContext(
        storage=MemoryStorage(), key=StorageKey(bot_id=1, chat_id=uid, user_id=uid)
    )


def _uk_ui(text: str) -> bool:
    stripped = text
    for noun in ALLOWED:
        stripped = stripped.replace(noun, "")
    # Catalog strings unique to Ukrainian UI
    for value in uk.STRINGS.values():
        if value and value in text and CYR.search(value):
            return True
    return bool(CYR.search(stripped))


async def test_english_onboarding_has_zero_ukrainian_ui(session, monkeypatch):
    recorder = Recorder()
    patch_replies(monkeypatch, recorder)

    async def fake_parse(session, text, pdf_base64=None):
        return {
            "birth_year": 2006,
            "interest_tags": ["startups"],
            "summary": "student",
            "format_preference": "any",
        }

    monkeypatch.setattr("oppfilter.profiles.parse_profile", fake_parse)
    session.add(Channel(tg_handle="packchan", is_shared_pack=True, status="monitored"))
    await session.commit()

    uid = 6101
    state = _state(uid)
    await start(make_message(uid, "/start", language_code="en"), state)
    await choose_language(make_callback(uid, "lang:en", language_code="en"), state)
    await receive_bio(
        make_message(uid, "I am a student interested in startups and grants."),
        state,
    )
    scanned = recorder.texts + recorder.keyboard_labels()
    assert scanned
    # Language buttons themselves are bilingual by design.
    scanned = [item for item in scanned if item not in {"🇺🇦 Українська", "🇬🇧 English"}]
    for item in scanned:
        assert not _uk_ui(item), item


async def test_language_switch_resends_keyboard(session, monkeypatch):
    recorder = Recorder()
    patch_replies(monkeypatch, recorder)
    from oppfilter.models import User, UserProfile

    user = User(telegram_id=6102, lang="uk", onboarded_at=None)
    session.add(user)
    await session.flush()
    session.add(UserProfile(user_id=user.id, interest_tags=["startups"], birth_year=2006))
    await session.commit()
    await choose_language(make_callback(6102, "lang:en"), _state(6102))
    labels = recorder.keyboard_labels()
    assert any(label == "👤 Profile" or "Profile" in label for label in labels)
    recorder.texts.clear()
    recorder.markups.clear()
    await language_menu(make_callback(6102, "lang:menu"))
    assert recorder.texts
