"""
Menu, profile, channels, settings, feedback, backfill, and data deletion.

Top-level navigation comes from the persistent reply keyboard, so these are
plain text handlers matching the button labels. Inline keyboards are kept only
where a choice belongs to one specific message -- a digest hour, a backfill
window, a plan, a card's thumbs up/down.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from sqlalchemy import delete, update

from oppfilter import digest, texts
from oppfilter.bot.common import get_user, is_entitled, main_kb
from oppfilter.db import session_scope
from oppfilter.models import DIGEST_SLOTS, Match, User
from oppfilter.taxonomy import label

log = logging.getLogger(__name__)
router = Router()

BACKFILL_COOLDOWN_HOURS = 24


@router.message(F.text == texts.BTN_HELP)
@router.message(Command("help"))
async def show_help(message: Message) -> None:
    await message.answer(texts.HELP, reply_markup=main_kb())


@router.message(F.text == texts.BTN_PROFILE)
async def show_profile(message: Message) -> None:
    async with session_scope() as session:
        user = await get_user(session, message.from_user.id)
        if user is None or user.profile is None:
            await message.answer(texts.ASK_ABOUT)
            return
        p = user.profile
        # Show everything the ranker is given, so the user can see exactly
        # what the matching is based on -- and correct it if it is wrong.
        lines = ["👤 <b>Твій профіль</b>", ""]
        if p.birth_year:
            lines.append(f"🎂 Рік народження: <b>{p.birth_year}</b>")
        if p.city or p.country:
            where = ", ".join(x for x in (p.city, p.country) if x)
            lines.append(f"📍 Локація: <b>{where}</b>")
        if p.citizenship:
            lines.append(f"🛂 Громадянство: <b>{p.citizenship}</b>")
        if p.education_level:
            lines.append(f"🎓 Освіта: <b>{p.education_level}</b>")
        if p.career_stage:
            lines.append(f"📈 Етап: <b>{p.career_stage}</b>")
        if p.current_role:
            lines.append(f"💼 Зараз: <b>{p.current_role}</b>")
        if p.languages:
            lines.append(f"🗣 Мови: <b>{', '.join(p.languages)}</b>")
        if p.skills:
            lines.append(f"🛠 Навички: <b>{', '.join(p.skills)}</b>")
        if p.interest_tags:
            lines.append(
                "🎯 Інтереси: <b>"
                + ", ".join(label(t) for t in p.interest_tags)
                + "</b>"
            )
        if p.experience:
            lines += ["", f"<b>💼 Досвід</b>\n{p.experience}"]
        if p.achievements:
            lines += ["", f"<b>🏆 Досягнення</b>\n{p.achievements}"]
        if p.goals:
            lines += ["", f"<b>🎯 Цілі</b>\n{p.goals}"]
        if p.constraints:
            lines += ["", f"<b>📌 Обмеження та плани</b>\n{p.constraints}"]
        if p.cv_summary:
            lines += ["", f"<b>📝 Підсумок</b>\n<i>{p.cv_summary}</i>"]
        lines += [
            "",
            "✏️ Щоб оновити — надішли новий опис себе "
            "або своє резюме 📎 (PDF) прямо сюди.",
        ]

    text = "\n".join(lines)
    # Telegram caps a message at 4096 characters; a rich profile can approach
    # that, so split on a paragraph boundary rather than risking a 400.
    if len(text) > 4000:
        cut = text.rfind("\n\n", 0, 4000)
        await message.answer(text[:cut])
        await message.answer(text[cut:].strip())
    else:
        await message.answer(text)


# The Channels screen lives in bot/channels.py, alongside adding and removing.


# ----------------------------------------------------------------------
# Settings
# ----------------------------------------------------------------------


def settings_keyboard(user: User) -> InlineKeyboardMarkup:
    """
    One button per row.

    Telegram sizes inline buttons to the narrowest column, so four per row
    truncated to "🕗...00" on a phone. Full-width rows can't truncate, and
    there are only four controls -- no reason to crowd them.
    """
    chosen = set(user.digest_hours or [])
    rows = [
        [
            InlineKeyboardButton(
                text=f"{'✅' if hour in chosen else '⬜'} {emoji} {name} — {hour}:00",
                callback_data=f"slot:{hour}",
            )
        ]
        for hour, (emoji, name) in DIGEST_SLOTS.items()
    ]
    rows.append(
        [
            InlineKeyboardButton(
                text="▶️ Увімкнути сповіщення" if user.paused else "⏸ Поставити на паузу",
                callback_data="pause:toggle",
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


def _settings_text(user: User) -> str:
    chosen = sorted(user.digest_hours or [])
    if not chosen:
        when = "❌ жодного слоту не обрано"
    else:
        when = "  ".join(
            f"{DIGEST_SLOTS[h][0]} {h}:00" for h in chosen if h in DIGEST_SLOTS
        )
    state = texts.SETTINGS_PAUSED if user.paused else texts.SETTINGS_ACTIVE
    return f"{texts.SETTINGS_TITLE}\n\n🕘 Дайджести: <b>{when}</b>\n{state}"


@router.message(F.text == texts.BTN_SETTINGS)
async def show_settings(message: Message) -> None:
    async with session_scope() as session:
        user = await get_user(session, message.from_user.id)
        if user is None:
            return
        await message.answer(_settings_text(user), reply_markup=settings_keyboard(user))


@router.callback_query(F.data.startswith("slot:"))
async def toggle_slot(callback: CallbackQuery) -> None:
    hour = int(callback.data.split(":", 1)[1])
    async with session_scope() as session:
        user = await get_user(session, callback.from_user.id)
        if user is None:
            await callback.answer()
            return

        chosen = set(user.digest_hours or [])
        chosen.symmetric_difference_update({hour})
        # Reassign rather than mutate: SQLAlchemy does not track in-place
        # changes to a plain ARRAY column, so a mutated list never persists.
        user.digest_hours = sorted(chosen)
        await session.flush()
        await callback.message.edit_text(
            _settings_text(user), reply_markup=settings_keyboard(user)
        )
    await callback.answer("✅" if hour in chosen else "➖")


@router.callback_query(F.data == "pause:toggle")
async def toggle_pause(callback: CallbackQuery) -> None:
    async with session_scope() as session:
        user = await get_user(session, callback.from_user.id)
        if user is None:
            await callback.answer()
            return
        user.paused = not user.paused
        await session.flush()
        await callback.message.edit_text(
            _settings_text(user), reply_markup=settings_keyboard(user)
        )
    await callback.answer("✅")


# ----------------------------------------------------------------------
# Billing
# ----------------------------------------------------------------------


@router.message(F.text == texts.BTN_BILLING)
async def billing(message: Message) -> None:
    from oppfilter.bot.billing import show_billing

    async with session_scope() as session:
        user = await get_user(session, message.from_user.id)
    if user is None:
        return
    await show_billing(message, user)


# ----------------------------------------------------------------------
# Backfill ("what did I miss")
# ----------------------------------------------------------------------


@router.message(F.text == texts.BTN_BACKFILL)
async def backfill_menu(message: Message) -> None:
    async with session_scope() as session:
        user = await get_user(session, message.from_user.id)
        if user is None:
            return
        if not is_entitled(user):
            await message.answer(texts.NOT_ENTITLED)
            return
        # Cooldown: this is the one user-triggered path that spends money, so
        # it must not be spammable.
        if user.last_backfill_at and datetime.now(
            timezone.utc
        ) - user.last_backfill_at < timedelta(hours=BACKFILL_COOLDOWN_HOURS):
            await message.answer(texts.BACKFILL_COOLDOWN)
            return

    await message.answer(
        texts.BACKFILL_PICK,
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(text="1 день", callback_data="bf:1"),
                    InlineKeyboardButton(text="7 днів", callback_data="bf:7"),
                    InlineKeyboardButton(text="14 днів", callback_data="bf:14"),
                ]
            ]
        ),
    )


@router.callback_query(F.data.startswith("bf:"))
async def run_backfill(callback: CallbackQuery, bot: Bot) -> None:
    days = int(callback.data.split(":", 1)[1])
    async with session_scope() as session:
        user = await get_user(session, callback.from_user.id)
        if user is None:
            await callback.answer()
            return
        user_id = user.id

    await callback.message.edit_text(texts.BACKFILL_RUNNING)
    sent = await digest.run_backfill(bot, user_id, days)
    if sent == 0:
        await callback.message.answer(texts.BACKFILL_EMPTY)
    await callback.answer()


# ----------------------------------------------------------------------
# Feedback
# ----------------------------------------------------------------------


@router.callback_query(F.data.startswith("fb:"))
async def feedback(callback: CallbackQuery) -> None:
    """
    Record a thumbs up/down on a delivered card.

    Collected from MVP, acted on in V2 -- there is no way to tune matching
    later without this history, and it costs nothing to start gathering now.
    """
    _, post_id, value = callback.data.split(":")
    async with session_scope() as session:
        user = await get_user(session, callback.from_user.id)
        if user is None:
            await callback.answer()
            return
        await session.execute(
            update(Match)
            .where(Match.user_id == user.id, Match.post_id == int(post_id))
            .values(feedback=int(value))
        )
    await callback.answer("Дякую! 🙌" if value == "1" else "Врахую 👌")


# ----------------------------------------------------------------------
# Data deletion
# ----------------------------------------------------------------------


@router.message(Command("delete_me"))
async def delete_me(message: Message) -> None:
    """Hard-delete everything about this user. Cascades handle the rest."""
    async with session_scope() as session:
        user = await get_user(session, message.from_user.id)
        if user is not None:
            await session.execute(delete(User).where(User.id == user.id))
    await message.answer(texts.DELETED)
