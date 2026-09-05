"""Shared helpers for the bot handlers."""

from __future__ import annotations

from datetime import UTC, datetime

from aiogram.types import KeyboardButton, Message, ReplyKeyboardMarkup
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from oppfilter import texts
from oppfilter.models import User

TELEGRAM_MESSAGE_LIMIT = 4096


async def get_user(session: AsyncSession, telegram_id: int) -> User | None:
    """Load a user with their profile eagerly attached."""
    return await session.scalar(
        select(User)
        .options(selectinload(User.profile))
        .where(User.telegram_id == telegram_id)
    )


def main_kb() -> ReplyKeyboardMarkup:
    """
    The persistent menu that sits above the input box.

    A reply keyboard rather than inline buttons: it stays put across the whole
    conversation, so the menu is always one tap away instead of being buried
    in a message the user has to scroll back to. Inline keyboards are still
    the right tool for choices attached to one specific message -- picking a
    plan, a digest hour, or reacting to a card.
    """
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text=texts.BTN_PROFILE),
                KeyboardButton(text=texts.BTN_CHANNELS),
            ],
            [
                KeyboardButton(text=texts.BTN_BACKFILL),
                KeyboardButton(text=texts.BTN_SETTINGS),
            ],
            [
                KeyboardButton(text=texts.BTN_BILLING),
                KeyboardButton(text=texts.BTN_HELP),
            ],
        ],
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder="Обери в меню або напиши повідомлення",
    )


def is_entitled(user: User) -> bool:
    return user.is_entitled(datetime.now(UTC))


async def send_long(message: Message, text: str) -> None:
    """
    Send text that may exceed Telegram's 4096-character cap.

    Splits on the nearest paragraph boundary before the cap rather than
    mid-word, so a rich profile or description reads as two messages instead
    of failing outright.
    """
    if len(text) <= TELEGRAM_MESSAGE_LIMIT - 96:
        await message.answer(text)
        return
    cut = text.rfind("\n\n", 0, TELEGRAM_MESSAGE_LIMIT - 96)
    if cut <= 0:
        cut = TELEGRAM_MESSAGE_LIMIT - 96
    await message.answer(text[:cut])
    await message.answer(text[cut:].strip())
