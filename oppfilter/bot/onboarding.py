"""
Onboarding: /start -> profile (text or CV) -> birth year -> channel pack -> trial.

The profile can arrive two ways, and both land in the same place: free text, or
a CV as a PDF. Claude reads PDFs natively as a document content block, so a CV
needs no parsing library -- just the bytes. We keep only the extracted profile;
the file itself is never stored.

The birth-year step is not optional politeness. Age eligibility is a hard
filter, and a user without a birth year is excluded from every post that states
an age range -- so if the parse did not confidently produce one, we ask
outright rather than guessing and quietly hiding half the feed from them.
"""

from __future__ import annotations

import base64
import logging
import re
from datetime import date, timedelta

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from sqlalchemy import select

from oppfilter import profiles, texts
from oppfilter.access import claim_grant_on_start
from oppfilter.analytics import track, track_error
from oppfilter.bot.common import get_user, main_kb, user_lang
from oppfilter.clock import now
from oppfilter.config import get_settings
from oppfilter.db import session_scope
from oppfilter.i18n import normalize_lang, t
from oppfilter.models import FREE, TRIAL, User, UserChannel, UserProfile
from oppfilter.notify_admin import notify_admins
from oppfilter.packs import subscribe_to_pack

log = logging.getLogger(__name__)
router = Router()
_settings = get_settings()

MIN_BIO_CHARS = 15

# The Bot API caps downloads at 20MB; stay under it with room to spare.
MAX_CV_BYTES = 15 * 1024 * 1024

# A PDF that yields less than this probably had no extractable text layer --
# a scan or a photo exported to PDF. Better to say so than to build a profile
# out of nothing.
MIN_USEFUL_PROFILE_FIELDS = 1


class Onboarding(StatesGroup):
    language = State()
    profile = State()
    birth_year = State()


def language_keyboard(language_code: str | None = None) -> InlineKeyboardMarkup:
    """Ukrainian is always first and is the default if the picker is ignored."""
    del language_code  # kept so existing callers can still pass Telegram's code
    uk_btn = InlineKeyboardButton(text=t("LANG_UK", "uk"), callback_data="lang:uk")
    en_btn = InlineKeyboardButton(text=t("LANG_EN", "en"), callback_data="lang:en")
    return InlineKeyboardMarkup(inline_keyboard=[[uk_btn, en_btn]])


@router.message(CommandStart())
async def start(message: Message, state: FSMContext) -> None:
    async with session_scope() as session:
        user = await get_user(session, message.from_user.id)
        if user is None:
            user = User(
                telegram_id=message.from_user.id,
                lang="uk",
                subscription_status=TRIAL,
                trial_ends_at=None,
                onboarded_at=None,
                username=(message.from_user.username or "").lower() or None,
                display_name=message.from_user.first_name,
            )
            session.add(user)
            await session.flush()
        was_free = user is not None and user.subscription_status == FREE
        claimed = await claim_grant_on_start(session, message.from_user)
        user = await get_user(session, message.from_user.id)
        await track(session, user, "start")
        if claimed is not None and claimed.subscription_status == FREE and not was_free:
            await track(session, claimed, "grant_claimed")
            bot = getattr(message, "bot", None)
            if bot is not None:
                await notify_admins(
                    bot,
                    f"@{claimed.username or claimed.telegram_id} joined with free access",
                    dedup_key=f"grant_claimed:{claimed.telegram_id}",
                )
        if user is not None and user.profile is not None:
            await message.answer(
                t("MENU_TITLE", user.lang), reply_markup=main_kb(user.lang)
            )
            return

    await message.answer(
        t("LANG_PROMPT", "uk"),
        reply_markup=language_keyboard(),
    )
    await state.set_state(Onboarding.language)


@router.message(Onboarding.language, F.text)
async def ignore_language_picker(message: Message, state: FSMContext) -> None:
    """If the picker is ignored, continue in Ukrainian."""
    if (message.text or "").startswith("/"):
        return
    async with session_scope() as session:
        user = await get_user(session, message.from_user.id)
        if user is None:
            return
        user.lang = "uk"
        await track(session, user, "language_chosen")
        lang = user.lang
    await message.answer(t("WELCOME", lang))
    text = (message.text or "").strip()
    if len(text) >= MIN_BIO_CHARS:
        await _build_profile(message, state, text=text, pdf_base64=None)
        return
    await message.answer(t("ASK_ABOUT", lang))
    await state.set_state(Onboarding.profile)


@router.callback_query(F.data.in_({"lang:uk", "lang:en"}))
async def choose_language(callback: CallbackQuery, state: FSMContext) -> None:
    lang = normalize_lang(callback.data.split(":", 1)[1])
    async with session_scope() as session:
        user = await get_user(session, callback.from_user.id)
        if user is None:
            await callback.answer()
            return
        previous = user.lang
        user.lang = lang
        await track(session, user, "language_chosen")
        if previous != lang:
            await track(session, user, "language_changed")
        onboarded = user.profile is not None
    if onboarded:
        try:
            await callback.message.edit_text(t("LANG_CHANGED", lang))
        except Exception:
            log.debug("could not edit language message")
        await callback.message.answer(t("LANG_CHANGED", lang), reply_markup=main_kb(lang))
    else:
        await callback.message.answer(t("WELCOME", lang))
        await callback.message.answer(t("ASK_ABOUT", lang))
        await state.set_state(Onboarding.profile)
    await callback.answer()


async def _download_pdf(bot: Bot, message: Message, lang: str) -> str | None:
    """
    Fetch a document and return it base64-encoded, or None if unusable.

    Replies to the user itself on rejection, so callers only handle the
    success path.
    """
    doc = message.document
    is_pdf = (doc.mime_type == "application/pdf") or (
        (doc.file_name or "").lower().endswith(".pdf")
    )
    telegram_id = getattr(getattr(message, "from_user", None), "id", None)

    async def _track_cv(code: str) -> None:
        if telegram_id is None:
            return
        async with session_scope() as session:
            user = await get_user(session, telegram_id)
            await track_error(session, user, code, telegram_id=telegram_id)

    if not is_pdf:
        await message.answer(t("CV_NOT_PDF", lang))
        await _track_cv("cv_not_pdf")
        return None
    if (doc.file_size or 0) > MAX_CV_BYTES:
        await message.answer(t("CV_TOO_BIG", lang))
        await _track_cv("cv_too_big")
        return None

    file = await bot.get_file(doc.file_id)
    buffer = await bot.download_file(file.file_path)
    # No newlines in the encoded string -- the API rejects wrapped base64.
    return base64.b64encode(buffer.read()).decode("ascii")


async def _build_profile(
    message: Message, state: FSMContext, *, text: str, pdf_base64: str | None
) -> None:
    """Parse whatever the user gave us into a profile, then move the flow on."""
    lang = await user_lang(message.from_user.id)
    thinking = await message.answer(
        t("CV_THINKING", lang) if pdf_base64 else t("PROFILE_THINKING", lang)
    )

    async with session_scope() as session:
        user = await get_user(session, message.from_user.id)
        if user is None:
            await state.clear()
            return
        lang = user.lang
        await track(session, user, "profile_submitted", kind="cv" if pdf_base64 else "text")

        data = await profiles.parse_profile(session, text, pdf_base64=pdf_base64)

        # A scanned CV parses to an empty object: nothing to build a profile
        # from, and silently accepting it would leave the user with a feed
        # tuned to nothing.
        if not data or not data.get("interest_tags"):
            await thinking.delete()
            await track(session, user, "profile_parse_failed")
            reason = profiles.last_fail_reason or (
                "cv_unreadable" if pdf_base64 else "parse_failed"
            )
            props = {"reason": reason}
            if profiles.last_stop_reason:
                props["stop_reason"] = str(profiles.last_stop_reason)[:32]
            await track_error(session, user, "profile_failed", **props)
            if pdf_base64:
                await track_error(session, user, "cv_unreadable")
            await message.answer(
                t("CV_UNREADABLE", lang) if pdf_base64 else t("PROFILE_FAILED", lang)
            )
            return

        profile = user.profile or UserProfile(user_id=user.id)
        profiles.apply_to_profile(profile, data, text)
        if profile.id is None:
            session.add(profile)
        await track(session, user, "profile_parsed_ok")

        birth_year = profile.birth_year
        summary = texts.profile_summary(
            profile.birth_year,
            profile.city,
            profile.interest_tags,
            profile.birth_date,
            lang,
        )
        has_channels = await session.scalar(
            select(UserChannel.id).where(UserChannel.user_id == user.id).limit(1)
        )

    await thinking.delete()
    await message.answer(summary)

    if birth_year is None:
        async with session_scope() as session:
            user = await get_user(session, message.from_user.id)
            if user is not None:
                await track(session, user, "birth_asked")
        await message.answer(t("ASK_BIRTH_YEAR", lang))
        await state.set_state(Onboarding.birth_year)
        return

    await state.clear()
    if has_channels:
        # Re-running the profile from the menu: nothing to set up again.
        await message.answer(t("CV_UPDATED", lang), reply_markup=main_kb(lang))
    else:
        await finish_setup(message)


@router.message(Onboarding.profile, F.document)
async def receive_cv_during_onboarding(
    message: Message, state: FSMContext, bot: Bot
) -> None:
    lang = await user_lang(message.from_user.id)
    pdf = await _download_pdf(bot, message, lang)
    if pdf is None:
        return
    await _build_profile(
        message,
        state,
        # A caption alongside the CV is real signal -- people use it to say
        # what they are actually looking for.
        text=(message.caption or "").strip() or t("CV_IN_FILE", lang),
        pdf_base64=pdf,
    )


@router.message(Onboarding.profile, F.text)
async def receive_bio(message: Message, state: FSMContext) -> None:
    lang = await user_lang(message.from_user.id)
    text = (message.text or "").strip()
    if len(text) < MIN_BIO_CHARS:
        await message.answer(t("PROFILE_FAILED", lang))
        return
    await _build_profile(message, state, text=text, pdf_base64=None)


_BIRTH_DATE_RE = re.compile(r"^(\d{1,2})\.(\d{1,2})\.(\d{4})$")


@router.message(Onboarding.birth_year, F.text)
async def receive_birth_year(message: Message, state: FSMContext) -> None:
    raw = (message.text or "").strip()
    current = now().year
    lang = await user_lang(message.from_user.id)

    birth_date: date | None = None
    year: int | None = None
    match = _BIRTH_DATE_RE.match(raw)
    if match:
        day, month, y = (int(g) for g in match.groups())
        try:
            birth_date = date(y, month, day)
        except ValueError:
            pass
        else:
            year = y
    elif raw.isdigit() and len(raw) == 4:
        year = int(raw)

    if year is None or not (current - 80 <= year <= current - 10):
        await message.answer(t("BAD_BIRTH_YEAR", lang))
        return

    async with session_scope() as session:
        user = await get_user(session, message.from_user.id)
        if user is None or user.profile is None:
            await state.clear()
            return
        user.profile.birth_year = year
        user.profile.birth_date = birth_date
        lang = user.lang
        has_channels = await session.scalar(
            select(UserChannel.id).where(UserChannel.user_id == user.id).limit(1)
        )

    await state.clear()
    if has_channels:
        await message.answer(t("CV_UPDATED", lang), reply_markup=main_kb(lang))
    else:
        await finish_setup(message)


@router.message(F.document)
async def receive_cv_anytime(message: Message, state: FSMContext, bot: Bot) -> None:
    """
    A CV sent outside onboarding updates the existing profile.

    Registered without a state filter, so it only runs when no onboarding
    state matched first.
    """
    async with session_scope() as session:
        user = await get_user(session, message.from_user.id)
        lang = user.lang if user is not None else "uk"
    if user is None:
        await message.answer(t("WELCOME", lang))
        await message.answer(t("ASK_ABOUT", lang))
        await state.set_state(Onboarding.profile)
        return

    pdf = await _download_pdf(bot, message, lang)
    if pdf is None:
        return
    await _build_profile(
        message,
        state,
        text=(message.caption or "").strip() or t("CV_IN_FILE", lang),
        pdf_base64=pdf,
    )


async def finish_setup(message: Message) -> None:
    """
    Turn the pack on automatically and hand over the menu.

    The pack is the default rather than an offer: it costs nothing per
    subscriber (the channels are collected and extracted once for everybody),
    and a new user with zero channels would otherwise sit there receiving
    nothing until they found a button. Anyone who wants a narrower feed can
    add their own channels in the Канали screen.
    """
    async with session_scope() as session:
        user = await get_user(session, message.from_user.id)
        if user is None:
            return
        count, _ = await subscribe_to_pack(session, user.id)
        current = now()
        if user.onboarded_at is None:
            user.onboarded_at = current
        started_trial = False
        if user.subscription_status == TRIAL and user.trial_ends_at is None:
            user.trial_ends_at = current + timedelta(days=_settings.trial_days)
            started_trial = True
        lang = user.lang
        await track(session, user, "onboarding_completed")
        if started_trial:
            await track(session, user, "trial_started")

    hours = ",".join(str(h) for h in (_settings.default_digest_hour_list or [8, 20]))
    await message.answer(texts.pack_activated(count, lang))
    await message.answer(
        texts.trial_notice(_settings.trial_days, lang, hours),
        reply_markup=main_kb(lang),
    )


@router.callback_query(F.data == "pack:on")
async def activate_pack(callback: CallbackQuery) -> None:
    """Re-enable the pack from the Канали screen if it was ever off."""
    async with session_scope() as session:
        user = await get_user(session, callback.from_user.id)
        if user is None:
            await callback.answer()
            return
        count, _ = await subscribe_to_pack(session, user.id)
        lang = user.lang

    await callback.message.edit_text(texts.pack_activated(count, lang))
    lang = await user_lang(callback.from_user.id)
    await callback.answer(t("OK", lang))


@router.message(Command("menu"))
async def menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    async with session_scope() as session:
        user = await get_user(session, message.from_user.id)
        lang = user.lang if user else "uk"
    await message.answer(t("MENU_TITLE", lang), reply_markup=main_kb(lang))
