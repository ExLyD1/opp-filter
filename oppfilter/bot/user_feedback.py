"""User feedback menu: ask, idea, or bug report. Entitlement is not required."""

from __future__ import annotations

from zoneinfo import ZoneInfo

from aiogram import Bot, F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from sqlalchemy import func, select

from oppfilter.analytics import track
from oppfilter.bot.common import get_user, user_lang
from oppfilter.clock import now
from oppfilter.config import get_settings
from oppfilter.db import session_scope
from oppfilter.escaping import escape_html
from oppfilter.i18n import t
from oppfilter.models import FeedbackMessage, User
from oppfilter.notify_admin import notify_admins

router = Router()

MAX_FEEDBACK_CHARS = 2000
DAILY_FEEDBACK_LIMIT = 5
KYIV = ZoneInfo("Europe/Kyiv")

CATEGORY_BY_CALLBACK = {
    "uf:ask": "ask",
    "uf:idea": "idea",
    "uf:bug": "bug",
}
CATEGORY_LABEL_KEYS = {
    "ask": "FEEDBACK_CAT_ASK",
    "idea": "FEEDBACK_CAT_IDEA",
    "bug": "FEEDBACK_CAT_BUG",
}


class UserFeedback(StatesGroup):
    waiting = State()


def cancel_keyboard(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=t("CANCEL", lang), callback_data="uf:cancel")]
        ]
    )


def _kyiv_day_start():
    local = now().astimezone(KYIV)
    start_local = local.replace(hour=0, minute=0, second=0, microsecond=0)
    return start_local.astimezone(now().tzinfo)


async def feedback_sent_today(session, user_id: int) -> int:
    return int(
        await session.scalar(
            select(func.count(FeedbackMessage.id)).where(
                FeedbackMessage.user_id == user_id,
                FeedbackMessage.created_at >= _kyiv_day_start(),
            )
        )
        or 0
    )


def format_admin_feedback(
    *,
    category: str,
    user: User,
    text: str,
) -> str:
    username = f"@{user.username}" if user.username else "немає"
    label = t(CATEGORY_LABEL_KEYS.get(category, "FEEDBACK_CAT_ASK"), "uk")
    return (
        "💬 <b>Зворотний зв'язок</b>\n"
        f"Категорія: {escape_html(label)}\n"
        f"Користувач: <code>{user.telegram_id}</code>\n"
        f"Username: {escape_html(username)}\n"
        f"Мова: {escape_html(user.lang)}\n\n"
        f"{escape_html(text)}"
    )


def reply_keyboard(feedback_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text="↩️ Відповісти", callback_data=f"uf:reply:{feedback_id}"
                )
            ]
        ]
    )


@router.callback_query(F.data.in_(set(CATEGORY_BY_CALLBACK)))
async def pick_feedback_category(callback: CallbackQuery, state: FSMContext) -> None:
    lang = await user_lang(callback.from_user.id)
    async with session_scope() as session:
        user = await get_user(session, callback.from_user.id)
        if user is None:
            await callback.message.answer(t("FEEDBACK_NEED_START", lang))
            await callback.answer()
            return
        lang = user.lang
        if await feedback_sent_today(session, user.id) >= DAILY_FEEDBACK_LIMIT:
            from oppfilter.analytics import track_error

            await track_error(session, user, "rate_limited", reason="feedback")
            await callback.message.answer(t("FEEDBACK_LIMIT", lang))
            await callback.answer()
            return
    await state.set_state(UserFeedback.waiting)
    await state.update_data(category=CATEGORY_BY_CALLBACK[callback.data])
    await callback.message.answer(
        t("FEEDBACK_PROMPT", lang), reply_markup=cancel_keyboard(lang)
    )
    await callback.answer()


@router.callback_query(F.data == "uf:cancel")
async def cancel_feedback(callback: CallbackQuery, state: FSMContext) -> None:
    lang = await user_lang(callback.from_user.id)
    await state.clear()
    try:
        await callback.message.edit_text(t("CANCELLED", lang))
    except Exception:
        await callback.message.answer(t("CANCELLED", lang))
    await callback.answer()


@router.message(UserFeedback.waiting, F.text)
async def receive_feedback_text(message: Message, state: FSMContext, bot: Bot) -> None:
    lang = await user_lang(message.from_user.id)
    text = (message.text or "").strip()
    if not text:
        await message.answer(t("FEEDBACK_EMPTY", lang), reply_markup=cancel_keyboard(lang))
        return
    if len(text) > MAX_FEEDBACK_CHARS:
        await message.answer(
            t("FEEDBACK_TOO_LONG", lang), reply_markup=cancel_keyboard(lang)
        )
        return

    data = await state.get_data()
    category = data.get("category") or "ask"
    async with session_scope() as session:
        user = await get_user(session, message.from_user.id)
        if user is None:
            await state.clear()
            await message.answer(t("FEEDBACK_NEED_START", lang))
            return
        lang = user.lang
        if await feedback_sent_today(session, user.id) >= DAILY_FEEDBACK_LIMIT:
            await state.clear()
            await message.answer(t("FEEDBACK_LIMIT", lang))
            return
        row = FeedbackMessage(user_id=user.id, category=category, text=text)
        session.add(row)
        await session.flush()
        feedback_id = row.id
        payload = format_admin_feedback(category=category, user=user, text=text)
        await track(session, user, "feedback_sent", category=category)

    await state.clear()
    await message.answer(t("FEEDBACK_THANKS", lang))
    if get_settings().admin_id_list:
        await notify_admins(bot, payload, buttons=reply_keyboard(feedback_id))
