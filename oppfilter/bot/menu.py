"""
Menu, profile, channels, settings, feedback, backfill, and data deletion.

Top-level navigation comes from the persistent reply keyboard, so these are
plain text handlers matching the button labels. Inline keyboards are kept only
where a choice belongs to one specific message -- a digest hour, a backfill
window, a plan, a card's thumbs up/down.
"""

from __future__ import annotations

import logging
from datetime import timedelta

from aiogram import Bot, F, Router
from aiogram.filters import Command
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from sqlalchemy import update

from oppfilter import digest, texts
from oppfilter.analytics import track, track_error
from oppfilter.bot.common import get_user, is_entitled, main_kb, send_long, user_lang
from oppfilter.clock import now
from oppfilter.db import session_scope
from oppfilter.i18n import en, t, uk
from oppfilter.models import DIGEST_SLOTS, Match, User

BTN_HELP = {uk.STRINGS["BTN_HELP"], en.STRINGS["BTN_HELP"]}
BTN_PROFILE = {uk.STRINGS["BTN_PROFILE"], en.STRINGS["BTN_PROFILE"]}
BTN_NOTIFICATIONS = {uk.STRINGS["BTN_NOTIFICATIONS"], en.STRINGS["BTN_NOTIFICATIONS"]}
BTN_SETTINGS = {uk.STRINGS["BTN_SETTINGS"], en.STRINGS["BTN_SETTINGS"]}
BTN_BILLING = {uk.STRINGS["BTN_BILLING"], en.STRINGS["BTN_BILLING"]}
BTN_BACKFILL = {uk.STRINGS["BTN_BACKFILL"], en.STRINGS["BTN_BACKFILL"]}
BTN_FEEDBACK = {uk.STRINGS["BTN_FEEDBACK"], en.STRINGS["BTN_FEEDBACK"]}
# Previous reply-keyboard labels, accepted for one release so a stale
# keyboard still works. The next interaction sends the current layout.
OLD_BTN_NOTIFICATIONS = {"⚙️ Сповіщення", "⚙️ Alerts"}
OLD_BTN_HELP = BTN_HELP

SLOT_KEYS = {8: "SLOT_MORNING", 14: "SLOT_MIDDAY", 20: "SLOT_EVENING"}

log = logging.getLogger(__name__)
router = Router()

BACKFILL_COOLDOWN_HOURS = 24


async def _refresh_keyboard_if_stale(message: Message, lang: str) -> None:
    """Users with last release's keyboard get the current one on the next tap."""
    text = message.text or ""
    if text in OLD_BTN_NOTIFICATIONS or text in OLD_BTN_HELP:
        await message.answer(t("MENU_TITLE", lang), reply_markup=main_kb(lang))


@router.message(F.text.in_(BTN_HELP | OLD_BTN_HELP))
@router.message(Command("help"))
async def show_help(message: Message) -> None:
    lang = await user_lang(message.from_user.id)
    await message.answer(t("HELP", lang), reply_markup=main_kb(lang))


@router.message(F.text.in_(BTN_PROFILE))
async def show_profile(message: Message) -> None:
    async with session_scope() as session:
        user = await get_user(session, message.from_user.id)
        if user is None or user.profile is None:
            lang = user.lang if user is not None else "uk"
            await message.answer(t("ASK_ABOUT", lang))
            return
        text = texts.profile_detail(user.profile, user.lang)

    await send_long(message, text)


def notifications_keyboard(user: User) -> InlineKeyboardMarkup:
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
                text=(
                    f"{'✅' if hour in chosen else '⬜'} {emoji} "
                    f"{t(SLOT_KEYS[hour], user.lang)} — {hour}:00"
                ),
                callback_data=f"slot:{hour}",
            )
        ]
        for hour, (emoji, _name) in DIGEST_SLOTS.items()
    ]
    rows.append(
        [
            InlineKeyboardButton(
                text=t("RESUME", user.lang)
                if user.paused
                else t("SETTINGS_PAUSED", user.lang),
                callback_data="pause:toggle",
            )
        ]
    )
    return InlineKeyboardMarkup(inline_keyboard=rows)


# Kept so existing imports and tests that still say "settings" for the
# digest-slot screen keep working during the rename.
settings_keyboard = notifications_keyboard


def _notifications_text(user: User) -> str:
    chosen = sorted(user.digest_hours or [])
    if not chosen:
        when = t("SETTINGS_NO_SLOT", user.lang)
    else:
        when = "  ".join(
            f"{DIGEST_SLOTS[h][0]} {h}:00" for h in chosen if h in DIGEST_SLOTS
        )
    state = (
        t("SETTINGS_PAUSED", user.lang) if user.paused else t("SETTINGS_ACTIVE", user.lang)
    )
    return f"{t('NOTIFICATIONS_TITLE', user.lang)}\n\n🕘 <b>{when}</b>\n{state}"


_settings_text = _notifications_text


def settings_menu_keyboard(user: User) -> InlineKeyboardMarkup:
    lang = user.lang
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                InlineKeyboardButton(
                    text=t("SETTINGS_LANGUAGE", lang), callback_data="lang:menu"
                )
            ],
            [
                InlineKeyboardButton(
                    text=t("SETTINGS_TZ_BTN", lang), callback_data="tz:show"
                )
            ],
            [
                InlineKeyboardButton(
                    text=t("SETTINGS_DELETE", lang), callback_data="del:ask"
                )
            ],
        ]
    )


def _settings_menu_text(user: User) -> str:
    return (
        f"{t('SETTINGS_TITLE', user.lang)}\n\n"
        f"{t('SETTINGS_TZ', user.lang, tz=user.tz)}\n"
        f"{t('SETTINGS_TZ_READONLY', user.lang)}"
    )


@router.message(F.text.in_(BTN_NOTIFICATIONS | OLD_BTN_NOTIFICATIONS))
async def show_notifications(message: Message) -> None:
    async with session_scope() as session:
        user = await get_user(session, message.from_user.id)
        if user is None:
            return
        lang = user.lang
        await message.answer(
            _notifications_text(user), reply_markup=notifications_keyboard(user)
        )
    await _refresh_keyboard_if_stale(message, lang)


@router.message(F.text.in_(BTN_SETTINGS))
async def show_settings(message: Message) -> None:
    async with session_scope() as session:
        user = await get_user(session, message.from_user.id)
        if user is None:
            return
        await message.answer(
            _settings_menu_text(user), reply_markup=settings_menu_keyboard(user)
        )


@router.callback_query(F.data == "tz:show")
async def show_timezone(callback: CallbackQuery) -> None:
    lang = await user_lang(callback.from_user.id)
    async with session_scope() as session:
        user = await get_user(session, callback.from_user.id)
        tz = user.tz if user is not None else "Europe/Kyiv"
        if user is not None:
            lang = user.lang
    await callback.answer(t("SETTINGS_TZ_ALERT", lang, tz=tz), show_alert=True)


@router.callback_query(F.data == "del:ask")
async def ask_delete_me(callback: CallbackQuery) -> None:
    lang = await user_lang(callback.from_user.id)
    await callback.message.answer(
        t("DELETE_CONFIRM", lang),
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text=t("DELETE_YES", lang), callback_data="del:yes"
                    ),
                    InlineKeyboardButton(text=t("DELETE_NO", lang), callback_data="del:no"),
                ]
            ]
        ),
    )
    await callback.answer()


@router.callback_query(F.data == "del:no")
async def cancel_delete_me(callback: CallbackQuery) -> None:
    lang = await user_lang(callback.from_user.id)
    try:
        await callback.message.edit_text(t("CANCELLED", lang))
    except Exception:
        log.debug("could not edit delete confirmation")
    await callback.answer()


@router.callback_query(F.data == "del:yes")
async def confirm_delete_me(callback: CallbackQuery) -> None:
    lang = await user_lang(callback.from_user.id)
    async with session_scope() as session:
        user = await get_user(session, callback.from_user.id)
        if user is not None:
            from oppfilter.bot.admin import hard_delete_user

            lang = user.lang
            await hard_delete_user(session, user)
    await callback.message.answer(t("DELETED", lang))
    await callback.answer()


def feedback_menu_keyboard(lang: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [InlineKeyboardButton(text=t("FEEDBACK_ASK", lang), callback_data="uf:ask")],
            [InlineKeyboardButton(text=t("FEEDBACK_IDEA", lang), callback_data="uf:idea")],
            [InlineKeyboardButton(text=t("FEEDBACK_BUG", lang), callback_data="uf:bug")],
        ]
    )


@router.message(F.text.in_(BTN_FEEDBACK))
async def show_feedback_menu(message: Message) -> None:
    lang = await user_lang(message.from_user.id)
    await message.answer(
        t("FEEDBACK_MENU", lang), reply_markup=feedback_menu_keyboard(lang)
    )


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
        await track(session, user, "settings_changed", field="digest_hours")
        await session.flush()
        await callback.message.edit_text(
            _notifications_text(user), reply_markup=notifications_keyboard(user)
        )
    lang = await user_lang(callback.from_user.id)
    await callback.answer(t("OK", lang))


@router.callback_query(F.data == "pause:toggle")
async def toggle_pause(callback: CallbackQuery) -> None:
    async with session_scope() as session:
        user = await get_user(session, callback.from_user.id)
        if user is None:
            await callback.answer()
            return
        user.paused = not user.paused
        await track(session, user, "settings_changed", field="paused")
        await session.flush()
        await callback.message.edit_text(
            _notifications_text(user), reply_markup=notifications_keyboard(user)
        )
        lang = user.lang
    await callback.answer(t("OK", lang))


@router.message(F.text.in_(BTN_BILLING))
async def billing(message: Message) -> None:
    from oppfilter.bot.billing import show_billing

    async with session_scope() as session:
        user = await get_user(session, message.from_user.id)
    if user is None:
        return
    await show_billing(message, user)


@router.message(F.text.in_(BTN_BACKFILL))
async def backfill_menu(message: Message) -> None:
    async with session_scope() as session:
        user = await get_user(session, message.from_user.id)
        if user is None:
            return
        lang = user.lang
        if not is_entitled(user):
            await track_error(session, user, "not_entitled_shown")
            await message.answer(t("NOT_ENTITLED", lang))
            return
        # Cooldown: this is the one user-triggered path that spends money, so
        # it must not be spammable.
        if user.last_backfill_at and now() - user.last_backfill_at < timedelta(
            hours=BACKFILL_COOLDOWN_HOURS
        ):
            await track_error(session, user, "rate_limited", reason="backfill_cooldown")
            await message.answer(t("BACKFILL_COOLDOWN", lang))
            return

    await message.answer(
        t("BACKFILL_PICK", lang),
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(text=t("BACKFILL_1", lang), callback_data="bf:1"),
                    InlineKeyboardButton(text=t("BACKFILL_7", lang), callback_data="bf:7"),
                    InlineKeyboardButton(
                        text=t("BACKFILL_14", lang), callback_data="bf:14"
                    ),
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
        lang = user.lang
        await track(session, user, "backfill_used", days=days)

    await callback.message.edit_text(t("BACKFILL_RUNNING", lang))
    sent = await digest.run_backfill(bot, user_id, days)
    if sent == 0:
        async with session_scope() as session:
            user = await get_user(session, callback.from_user.id)
            await track_error(session, user, "backfill_empty")
        await callback.message.answer(t("BACKFILL_EMPTY", lang))
    await callback.answer()


@router.callback_query(F.data.startswith("rate:"))
async def rating_callback(callback: CallbackQuery) -> None:
    from oppfilter.feedback import save_comment, save_rating, skip_keyboard

    value = callback.data.split(":", 1)[1]
    async with session_scope() as session:
        user = await get_user(session, callback.from_user.id)
        if user is None:
            await callback.answer()
            return
        if value == "skip":
            await save_comment(session, user, None, callback.bot)
            await callback.message.answer(t("FORM_THANKS", user.lang))
        elif value.isdigit():
            form = await save_rating(session, user, int(value), callback.bot)
            if form is not None:
                await callback.message.answer(
                    t("FORM_COMMENT", user.lang),
                    reply_markup=skip_keyboard(user.lang),
                )
    await callback.answer()


def _feedback_markup(post_id: int, lang: str, chosen: str) -> InlineKeyboardMarkup:
    labels = {
        "up": t("FB_UP", lang),
        "down": t("FB_DOWN", lang),
        "applied": t("FB_APPLIED", lang),
    }
    row = []
    for key in ("up", "down", "applied"):
        prefix = "• " if key == chosen else ""
        row.append(
            InlineKeyboardButton(
                text=f"{prefix}{labels[key]}", callback_data=f"fb:{post_id}:{key}"
            )
        )
    return InlineKeyboardMarkup(inline_keyboard=[row])


@router.callback_query(F.data.startswith("fb:"))
async def feedback(callback: CallbackQuery) -> None:
    """
    Record a thumbs up/down on a delivered card.

    Collected from MVP, acted on in V2 -- there is no way to tune matching
    later without this history, and it costs nothing to start gathering now.
    """
    _, post_id, value = callback.data.split(":")
    mapped = {
        "1": "up",
        "-1": "down",
        "up": "up",
        "down": "down",
        "applied": "applied",
    }.get(value)
    if mapped is None:
        await callback.answer()
        return
    async with session_scope() as session:
        user = await get_user(session, callback.from_user.id)
        if user is None:
            await callback.answer()
            return
        values: dict = {}
        if mapped == "applied":
            values["applied_at"] = now()
            values["feedback"] = 1
        else:
            values["feedback"] = 1 if mapped == "up" else -1
        result = await session.execute(
            update(Match)
            .where(Match.user_id == user.id, Match.post_id == int(post_id))
            .values(**values)
        )
        if result.rowcount == 0:
            lang = user.lang
            await callback.answer(t("NOT_YOUR_CARD", lang), show_alert=True)
            return
        await track(session, user, "card_feedback", value=mapped)
        lang = user.lang
    try:
        await callback.message.edit_reply_markup(
            reply_markup=_feedback_markup(int(post_id), lang, mapped)
        )
    except Exception:
        log.debug("could not edit feedback markup")
    await callback.answer(t("OK", lang))


@router.callback_query(F.data.in_({"ck:yes", "ck:no"}))
async def checkin_answer(callback: CallbackQuery, bot: Bot) -> None:
    from oppfilter.checkins import answer_checkin

    async with session_scope() as session:
        user = await get_user(session, callback.from_user.id)
        if user is None:
            await callback.answer()
            return
        await answer_checkin(
            session, user, "yes" if callback.data == "ck:yes" else "no", bot
        )
        lang = user.lang
    await callback.answer(t("OK", lang))


@router.callback_query(F.data == "lang:menu")
async def language_menu(callback: CallbackQuery) -> None:
    from oppfilter.bot.onboarding import language_keyboard

    lang = await user_lang(callback.from_user.id)
    await callback.message.answer(
        t("LANG_PROMPT", lang),
        reply_markup=language_keyboard(),
    )
    await callback.answer()


@router.callback_query(F.data == "pause:resume")
async def resume_from_pause(callback: CallbackQuery) -> None:
    async with session_scope() as session:
        user = await get_user(session, callback.from_user.id)
        if user:
            user.paused = False
            user.pause_reason = None
            await track(session, user, "resumed")
            lang = user.lang
        else:
            lang = "uk"
    await callback.message.answer(t("MENU_TITLE", lang), reply_markup=main_kb(lang))
    await callback.answer(t("OK", lang))


@router.message(F.text)
async def maybe_form_comment(message: Message) -> None:
    from sqlalchemy import select

    from oppfilter.feedback import save_comment
    from oppfilter.models import FeedbackForm

    async with session_scope() as session:
        user = await get_user(session, message.from_user.id)
        if user is None:
            return
        form = await session.scalar(
            select(FeedbackForm).where(
                FeedbackForm.user_id == user.id,
                FeedbackForm.rating.is_not(None),
                FeedbackForm.answered_at.is_(None),
            )
        )
        if form is None:
            return
        await save_comment(session, user, message.text, message.bot)
        await message.answer(t("FORM_THANKS", user.lang))


@router.message(Command("delete_me"))
async def delete_me(message: Message) -> None:
    """Ask for confirmation, then hard-delete. Cascades handle the rest."""
    lang = await user_lang(message.from_user.id)
    await message.answer(
        t("DELETE_CONFIRM", lang),
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text=t("DELETE_YES", lang), callback_data="del:yes"
                    ),
                    InlineKeyboardButton(text=t("DELETE_NO", lang), callback_data="del:no"),
                ]
            ]
        ),
    )
