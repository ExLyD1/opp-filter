"""
Channel management: the shared pack, and the user's own channels.

Two ways in, per the spec, and they are not exclusive:

* the founder's curated "Можливості" pack — one tap, no setup
* the user's own channel links — anyone can add any public channel

Adding a channel is cheap on purpose. If someone else already follows it, the
channel is already being collected and extracted, so a second subscriber costs
nothing at all. A genuinely new channel adds only its own posts to the shared
extraction stream.

The bot itself never opens an MTProto connection. It used to resolve a handle
here, on the spot -- but that meant a second client on the same monitoring
session the collector uses, which is exactly the concurrent-client pattern
that risks a ban (see collector.py). A new handle is recorded as
PENDING_RESOLVE and the collector's next sweep verifies and promotes it.
"""

from __future__ import annotations

import logging
import re

from aiogram import F, Router
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from oppfilter import texts
from oppfilter.bot.common import get_user, main_kb
from oppfilter.db import session_scope
from oppfilter.i18n import en, t, uk
from oppfilter.models import (
    FAILED,
    MONITORED,
    MTPROTO,
    PENDING_RESOLVE,
    SUBSCRIBED,
    Channel,
    User,
    UserChannel,
)

BTN_CHANNELS = {uk.STRINGS["BTN_CHANNELS"], en.STRINGS["BTN_CHANNELS"]}

log = logging.getLogger(__name__)
router = Router()

ADD_RATE_PER_HOUR = 20

STATUS_ICON = {PENDING_RESOLVE: "⏳ ", FAILED: "⚠️ "}

# @name, t.me/name, https://t.me/name, or a bare handle on its own line.
HANDLE_RE = re.compile(
    r"(?:https?://)?(?:t\.me/|telegram\.me/|@)([A-Za-z][A-Za-z0-9_]{3,31})",
    re.IGNORECASE,
)


class AddChannel(StatesGroup):
    waiting = State()


class SubscriptionResult:
    def __init__(self) -> None:
        self.added: list[str] = []
        self.pending: list[str] = []
        self.already: list[str] = []
        self.failed: list[str] = []


async def subscribe_channels(
    session: AsyncSession, user: User, handles: list[str]
) -> SubscriptionResult:
    """
    Link a user to each handle they gave, creating unresolved channels as
    needed. Never touches MTProto -- see the module docstring.
    """
    result = SubscriptionResult()
    own_count = (
        await session.scalar(
            select(func.count(Channel.id))
            .join(UserChannel, UserChannel.channel_id == Channel.id)
            .where(
                UserChannel.user_id == user.id,
                Channel.is_shared_pack.is_(False),
            )
        )
        or 0
    )

    for handle in handles:
        # No product cap. A per-hour add-rate is enforced by the handler.

        channel = await session.scalar(
            select(Channel).where(Channel.tg_handle.ilike(handle))
        )
        if channel is not None and channel.status == FAILED:
            result.failed.append(f"@{handle}")
            continue

        if channel is None:
            channel = Channel(
                tg_handle=handle,
                is_shared_pack=False,
                added_by_user_id=user.id,
                monitoring_method=MTPROTO,
                status=PENDING_RESOLVE,
            )
            session.add(channel)
            await session.flush()

        link = await session.scalar(
            select(UserChannel).where(
                UserChannel.user_id == user.id,
                UserChannel.channel_id == channel.id,
            )
        )
        if link is not None:
            result.already.append(channel.title or f"@{handle}")
            continue

        session.add(UserChannel(user_id=user.id, channel_id=channel.id))
        own_count += 1
        if channel.status == MONITORED:
            result.added.append(channel.title or f"@{handle}")
        else:
            result.pending.append(channel.title or f"@{handle}")

    return result


def channels_keyboard(has_pack: bool, has_own: bool, lang: str) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text=t("BTN_ADD_CHANNEL", lang), callback_data="ch:add")]]
    if not has_pack:
        rows.append(
            [InlineKeyboardButton(text=t("BTN_ENABLE_PACK", lang), callback_data="pack:on")]
        )
    if has_own:
        rows.append(
            [
                InlineKeyboardButton(
                    text=t("BTN_REMOVE_CHANNEL", lang), callback_data="ch:rm"
                )
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def render_channels(message: Message, telegram_id: int) -> None:
    async with session_scope() as session:
        user = await get_user(session, telegram_id)
        if user is None:
            return
        lang = user.lang
        rows = list(
            (
                await session.execute(
                    select(
                        Channel.title,
                        Channel.tg_handle,
                        Channel.is_shared_pack,
                        Channel.status,
                    )
                    .join(UserChannel, UserChannel.channel_id == Channel.id)
                    .where(
                        UserChannel.user_id == user.id,
                        UserChannel.status == SUBSCRIBED,
                    )
                    .order_by(Channel.is_shared_pack.desc(), Channel.tg_handle)
                )
            ).all()
        )

    names = [
        STATUS_ICON.get(status, "") + (title or f"@{handle}")
        for title, handle, _, status in rows
    ]
    pack = sum(1 for *_, is_pack, _ in rows if is_pack)
    own = len(rows) - pack

    await message.answer(
        texts.channels_list(names, pack, own, lang),
        reply_markup=channels_keyboard(has_pack=pack > 0, has_own=own > 0, lang=lang),
    )


@router.message(F.text.in_(BTN_CHANNELS))
async def show_channels(message: Message) -> None:
    await render_channels(message, message.from_user.id)


@router.callback_query(F.data == "ch:add")
async def ask_for_link(callback: CallbackQuery, state: FSMContext) -> None:
    async with session_scope() as session:
        user = await get_user(session, callback.from_user.id)
        lang = user.lang if user is not None else "uk"
    await callback.message.answer(t("ASK_CHANNEL_LINK", lang))
    await state.set_state(AddChannel.waiting)
    await callback.answer()


@router.message(AddChannel.waiting, F.text)
async def add_channels(message: Message, state: FSMContext) -> None:
    handles = list(dict.fromkeys(HANDLE_RE.findall(message.text or "")))
    await state.clear()
    if not handles:
        async with session_scope() as session:
            user = await get_user(session, message.from_user.id)
            lang = user.lang if user is not None else "uk"
        await message.answer(
            texts.channels_added([], [], [], [], lang), reply_markup=main_kb(lang)
        )
        return

    async with session_scope() as session:
        user = await get_user(session, message.from_user.id)
        if user is None:
            return
        from datetime import timedelta

        from sqlalchemy import func, select

        from oppfilter.analytics import track
        from oppfilter.clock import now
        from oppfilter.i18n import t
        from oppfilter.models import UserEvent

        recent_adds = (
            await session.scalar(
                select(func.count(UserEvent.id)).where(
                    UserEvent.user_id == user.id,
                    UserEvent.event == "channel_added",
                    UserEvent.created_at >= now() - timedelta(hours=1),
                )
            )
            or 0
        )
        if recent_adds + len(handles) > ADD_RATE_PER_HOUR:
            from oppfilter.analytics import track_error

            await track_error(session, user, "rate_limited", reason="channel_adds")
            await message.answer(t("SLOW_DOWN", user.lang))
            return
        result = await subscribe_channels(session, user, handles)
        lang = user.lang
        for _handle in result.added + result.pending:
            await track(session, user, "channel_added")

    await message.answer(
        texts.channels_added(
            result.added, result.pending, result.already, result.failed, lang
        )
    )
    await render_channels(message, message.from_user.id)


@router.callback_query(F.data == "ch:rm")
async def list_removable(callback: CallbackQuery) -> None:
    """Only the user's own channels are removable, not the shared pack."""
    async with session_scope() as session:
        user = await get_user(session, callback.from_user.id)
        if user is None:
            await callback.answer()
            return
        lang = user.lang
        rows = list(
            (
                await session.execute(
                    select(Channel.id, Channel.title, Channel.tg_handle)
                    .join(UserChannel, UserChannel.channel_id == Channel.id)
                    .where(
                        UserChannel.user_id == user.id,
                        Channel.is_shared_pack.is_(False),
                    )
                    .order_by(Channel.tg_handle)
                    .limit(20)
                )
            ).all()
        )

    if not rows:
        await callback.answer()
        return

    await callback.message.answer(
        t("BTN_REMOVE_CHANNEL", lang),
        reply_markup=InlineKeyboardMarkup(
            inline_keyboard=[
                [
                    InlineKeyboardButton(
                        text=f"🗑 {title or '@' + handle}",
                        callback_data=f"chrm:{cid}",
                    )
                ]
                for cid, title, handle in rows
            ]
        ),
    )
    await callback.answer()


@router.callback_query(F.data.startswith("chrm:"))
async def remove_channel(callback: CallbackQuery) -> None:
    """
    Unsubscribe the user. The Channel row itself stays.

    Someone else may follow it, and its posts and analyses are shared -- so
    deleting the channel would throw away work already paid for.
    """
    channel_id = int(callback.data.split(":", 1)[1])
    async with session_scope() as session:
        user = await get_user(session, callback.from_user.id)
        if user is None:
            await callback.answer()
            return
        link = await session.scalar(
            select(UserChannel).where(
                UserChannel.user_id == user.id,
                UserChannel.channel_id == channel_id,
            )
        )
        channel = await session.get(Channel, channel_id)
        if link is not None:
            await session.delete(link)
        lang = user.lang
        name = (channel.title if channel else None) or t("CHANNEL_FALLBACK", lang)

    await callback.message.edit_text(texts.channel_removed(name, lang))
    await callback.answer(t("OK", lang))
