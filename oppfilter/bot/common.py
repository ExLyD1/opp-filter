"""Shared helpers for the bot handlers."""

from __future__ import annotations

from aiogram.types import KeyboardButton, Message, ReplyKeyboardMarkup
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from oppfilter.clock import now
from oppfilter.i18n import t
from oppfilter.models import User

TELEGRAM_MESSAGE_LIMIT = 4096


async def get_user(session: AsyncSession, telegram_id: int) -> User | None:
    """Load a user with their profile eagerly attached."""
    return await session.scalar(
        select(User)
        .options(selectinload(User.profile))
        .where(User.telegram_id == telegram_id)
    )


def main_kb(lang: str = "uk") -> ReplyKeyboardMarkup:
    return ReplyKeyboardMarkup(
        keyboard=[
            [
                KeyboardButton(text=t("BTN_PROFILE", lang)),
                KeyboardButton(text=t("BTN_CHANNELS", lang)),
            ],
            [
                KeyboardButton(text=t("BTN_BACKFILL", lang)),
                KeyboardButton(text=t("BTN_NOTIFICATIONS", lang)),
            ],
            [
                KeyboardButton(text=t("BTN_BILLING", lang)),
                KeyboardButton(text=t("BTN_SETTINGS", lang)),
            ],
            [
                KeyboardButton(text=t("BTN_FEEDBACK", lang)),
            ],
        ],
        resize_keyboard=True,
        is_persistent=True,
        input_field_placeholder=t("PLACEHOLDER", lang),
    )


def is_entitled(user: User) -> bool:
    return user.is_entitled(now())


async def user_lang(telegram_id: int) -> str:
    from oppfilter.db import session_scope

    async with session_scope() as session:
        user = await get_user(session, telegram_id)
        return user.lang if user is not None else "uk"


async def send_long(message: Message, text: str) -> None:
    if len(text) <= TELEGRAM_MESSAGE_LIMIT - 96:
        await message.answer(text)
        return
    cut = text.rfind("\n\n", 0, TELEGRAM_MESSAGE_LIMIT - 96)
    if cut <= 0:
        cut = TELEGRAM_MESSAGE_LIMIT - 96
    await message.answer(text[:cut])
    await message.answer(text[cut:].strip())
