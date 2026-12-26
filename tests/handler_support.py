"""Patch aiogram reply helpers so handler tests can scan outbound copy."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock


class Recorder:
    def __init__(self) -> None:
        self.texts: list[str] = []
        self.markups: list[object] = []

    def add(self, text: str | None, markup=None) -> None:
        if text:
            self.texts.append(text)
        if markup is not None:
            self.markups.append(markup)

    def keyboard_labels(self) -> list[str]:
        labels: list[str] = []
        for markup in self.markups:
            keyboard = getattr(markup, "keyboard", None) or getattr(
                markup, "inline_keyboard", None
            )
            if not keyboard:
                continue
            for row in keyboard:
                for button in row:
                    labels.append(button.text)
        return labels


def patch_replies(monkeypatch, recorder: Recorder) -> None:
    async def answer(self, text, **kwargs):
        recorder.add(text, kwargs.get("reply_markup"))
        return SimpleNamespace(delete=AsyncMock())

    async def edit_text(self, text, **kwargs):
        recorder.add(text, kwargs.get("reply_markup"))
        return SimpleNamespace()

    async def edit_reply_markup(self, **kwargs):
        recorder.add(None, kwargs.get("reply_markup"))
        return SimpleNamespace()

    async def delete(self):
        return True

    async def cb_answer(self, *args, **kwargs):
        return True

    monkeypatch.setattr("aiogram.types.Message.answer", answer)
    monkeypatch.setattr("aiogram.types.Message.edit_text", edit_text)
    monkeypatch.setattr("aiogram.types.Message.edit_reply_markup", edit_reply_markup)
    monkeypatch.setattr("aiogram.types.Message.delete", delete)
    monkeypatch.setattr("aiogram.types.CallbackQuery.answer", cb_answer)
