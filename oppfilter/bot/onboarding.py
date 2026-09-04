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
from datetime import datetime, timedelta, timezone

from aiogram import Bot, F, Router
from aiogram.filters import Command, CommandStart
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    Message,
)
from sqlalchemy import select

from oppfilter import profiles, texts
from oppfilter.bot.common import get_user, main_kb
from oppfilter.config import get_settings
from oppfilter.db import session_scope
from oppfilter.models import TRIAL, User, UserChannel, UserProfile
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
    profile = State()
    birth_year = State()


@router.message(CommandStart())
async def start(message: Message, state: FSMContext) -> None:
    async with session_scope() as session:
        user = await get_user(session, message.from_user.id)
        if user is None:
            user = User(
                telegram_id=message.from_user.id,
                lang=(message.from_user.language_code or "uk")[:8],
                subscription_status=TRIAL,
                trial_ends_at=datetime.now(timezone.utc)
                + timedelta(days=_settings.trial_days),
            )
            session.add(user)
        elif user.profile is not None:
            # Returning user -- don't re-run onboarding over their profile.
            await message.answer(texts.MENU_TITLE, reply_markup=main_kb())
            return

    # Two messages, not three: what this is, then what to do about it.
    await message.answer(texts.WELCOME)
    await message.answer(texts.ASK_ABOUT)
    await state.set_state(Onboarding.profile)


# ----------------------------------------------------------------------
# Profile intake
# ----------------------------------------------------------------------


async def _download_pdf(bot: Bot, message: Message) -> str | None:
    """
    Fetch a document and return it base64-encoded, or None if unusable.

    Replies to the user itself on rejection, so callers only handle the
    success path.
    """
    doc = message.document
    is_pdf = (doc.mime_type == "application/pdf") or (
        (doc.file_name or "").lower().endswith(".pdf")
    )
    if not is_pdf:
        await message.answer(texts.CV_NOT_PDF)
        return None
    if (doc.file_size or 0) > MAX_CV_BYTES:
        await message.answer(texts.CV_TOO_BIG)
        return None

    file = await bot.get_file(doc.file_id)
    buffer = await bot.download_file(file.file_path)
    # No newlines in the encoded string -- the API rejects wrapped base64.
    return base64.b64encode(buffer.read()).decode("ascii")


async def _build_profile(
    message: Message, state: FSMContext, *, text: str, pdf_base64: str | None
) -> None:
    """Parse whatever the user gave us into a profile, then move the flow on."""
    thinking = await message.answer(
        texts.CV_THINKING if pdf_base64 else texts.PROFILE_THINKING
    )

    async with session_scope() as session:
        user = await get_user(session, message.from_user.id)
        if user is None:
            await state.clear()
            return

        data = await profiles.parse_profile(session, text, pdf_base64=pdf_base64)

        # A scanned CV parses to an empty object: nothing to build a profile
        # from, and silently accepting it would leave the user with a feed
        # tuned to nothing.
        if not data or not data.get("interest_tags"):
            await thinking.delete()
            await message.answer(texts.CV_UNREADABLE if pdf_base64 else texts.PROFILE_FAILED)
            return

        profile = user.profile or UserProfile(user_id=user.id)
        profiles.apply_to_profile(profile, data, text)
        if profile.id is None:
            session.add(profile)

        birth_year = profile.birth_year
        summary = texts.profile_summary(
            profile.birth_year, profile.city, profile.interest_tags
        )
        has_channels = await session.scalar(
            select(UserChannel.id).where(UserChannel.user_id == user.id).limit(1)
        )

    await thinking.delete()
    await message.answer(summary)

    if birth_year is None:
        await message.answer(texts.ASK_BIRTH_YEAR)
        await state.set_state(Onboarding.birth_year)
        return

    await state.clear()
    if has_channels:
        # Re-running the profile from the menu: nothing to set up again.
        await message.answer(texts.CV_UPDATED, reply_markup=main_kb())
    else:
        await finish_setup(message)


@router.message(Onboarding.profile, F.document)
async def receive_cv_during_onboarding(
    message: Message, state: FSMContext, bot: Bot
) -> None:
    pdf = await _download_pdf(bot, message)
    if pdf is None:
        return
    await _build_profile(
        message,
        state,
        # A caption alongside the CV is real signal -- people use it to say
        # what they are actually looking for.
        text=(message.caption or "").strip() or "(інформація в резюме)",
        pdf_base64=pdf,
    )


@router.message(Onboarding.profile, F.text)
async def receive_bio(message: Message, state: FSMContext) -> None:
    text = (message.text or "").strip()
    if len(text) < MIN_BIO_CHARS:
        await message.answer(texts.PROFILE_FAILED)
        return
    await _build_profile(message, state, text=text, pdf_base64=None)


@router.message(Onboarding.birth_year, F.text)
async def receive_birth_year(message: Message, state: FSMContext) -> None:
    raw = (message.text or "").strip()
    year = int(raw) if raw.isdigit() and len(raw) == 4 else None
    current = datetime.now(timezone.utc).year
    if year is None or not (current - 80 <= year <= current - 10):
        await message.answer(texts.BAD_BIRTH_YEAR)
        return

    async with session_scope() as session:
        user = await get_user(session, message.from_user.id)
        if user and user.profile:
            user.profile.birth_year = year
        has_channels = await session.scalar(
            select(UserChannel.id)
            .where(UserChannel.user_id == user.id)
            .limit(1)
        )

    await state.clear()
    if has_channels:
        await message.answer(texts.CV_UPDATED, reply_markup=main_kb())
    else:
        await finish_setup(message)


# ----------------------------------------------------------------------
# Updating the profile later
# ----------------------------------------------------------------------


@router.message(F.document)
async def receive_cv_anytime(message: Message, state: FSMContext, bot: Bot) -> None:
    """
    A CV sent outside onboarding updates the existing profile.

    Registered without a state filter, so it only runs when no onboarding
    state matched first.
    """
    async with session_scope() as session:
        user = await get_user(session, message.from_user.id)
    if user is None:
        await message.answer(texts.WELCOME)
        await message.answer(texts.ASK_ABOUT)
        await state.set_state(Onboarding.profile)
        return

    pdf = await _download_pdf(bot, message)
    if pdf is None:
        return
    await _build_profile(
        message,
        state,
        text=(message.caption or "").strip() or "(інформація в резюме)",
        pdf_base64=pdf,
    )


# ----------------------------------------------------------------------
# Channel pack
# ----------------------------------------------------------------------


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

    await message.answer(texts.pack_activated(count))
    await message.answer(
        texts.trial_notice(_settings.trial_days), reply_markup=main_kb()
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

    await callback.message.edit_text(texts.pack_activated(count))
    await callback.answer("✅")


@router.message(Command("menu"))
async def menu(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer(texts.MENU_TITLE, reply_markup=main_kb())
