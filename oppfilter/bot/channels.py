"""
Channel management: the shared pack, and the user's own channels.

Two ways in, per the spec, and they are not exclusive:

* the founder's curated "Можливості" pack — one tap, no setup
* the user's own channel links — anyone can add any public channel

Adding a channel is cheap on purpose. If someone else already follows it, the
channel is already being collected and extracted, so a second subscriber costs
nothing at all. A genuinely new channel adds only its own posts to the shared
extraction stream.

Public channels are read WITHOUT joining them, which is why adding one is
usually instant and carries no ban risk. Only private channels need the
rate-limited join queue in collector.py.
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
from telethon.errors import ChannelPrivateError, FloodWaitError, RPCError

from oppfilter import texts
from oppfilter.bot.common import get_user, main_kb
from oppfilter.collector import make_client
from oppfilter.db import session_scope
from oppfilter.models import MONITORED, MTPROTO, Channel, UserChannel

log = logging.getLogger(__name__)
router = Router()

MAX_OWN_CHANNELS = 30

# @name, t.me/name, https://t.me/name, or a bare handle on its own line.
HANDLE_RE = re.compile(
    r"(?:https?://)?(?:t\.me/|telegram\.me/|@)([A-Za-z][A-Za-z0-9_]{3,31})",
    re.IGNORECASE,
)


class AddChannel(StatesGroup):
    waiting = State()


def channels_keyboard(has_pack: bool, has_own: bool) -> InlineKeyboardMarkup:
    rows = [[InlineKeyboardButton(text=texts.BTN_ADD_CHANNEL, callback_data="ch:add")]]
    if not has_pack:
        rows.append(
            [InlineKeyboardButton(text=texts.BTN_ENABLE_PACK, callback_data="pack:on")]
        )
    if has_own:
        rows.append(
            [
                InlineKeyboardButton(
                    text=texts.BTN_REMOVE_CHANNEL, callback_data="ch:rm"
                )
            ]
        )
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def render_channels(message: Message, telegram_id: int) -> None:
    async with session_scope() as session:
        user = await get_user(session, telegram_id)
        if user is None:
            return
        rows = list(
            (
                await session.execute(
                    select(Channel.title, Channel.tg_handle, Channel.is_shared_pack)
                    .join(UserChannel, UserChannel.channel_id == Channel.id)
                    .where(
                        UserChannel.user_id == user.id,
                        UserChannel.status == "active",
                    )
                    .order_by(Channel.is_shared_pack.desc(), Channel.tg_handle)
                )
            ).all()
        )

    names = [title or f"@{handle}" for title, handle, _ in rows]
    pack = sum(1 for *_, is_pack in rows if is_pack)
    own = len(rows) - pack

    await message.answer(
        texts.channels_list(names, pack, own),
        reply_markup=channels_keyboard(has_pack=pack > 0, has_own=own > 0),
    )


@router.message(F.text == texts.BTN_CHANNELS)
async def show_channels(message: Message) -> None:
    await render_channels(message, message.from_user.id)


@router.callback_query(F.data == "ch:add")
async def ask_for_link(callback: CallbackQuery, state: FSMContext) -> None:
    await callback.message.answer(texts.ASK_CHANNEL_LINK)
    await state.set_state(AddChannel.waiting)
    await callback.answer()


@router.message(AddChannel.waiting, F.text)
async def add_channels(message: Message, state: FSMContext) -> None:
    """
    Resolve each handle against Telegram, then subscribe the user.

    Resolution happens once per handle here rather than being deferred, so the
    user finds out immediately whether a channel is usable -- a private channel
    that silently never produces posts is a much worse experience than an
    upfront "can't read this one".
    """
    handles = list(dict.fromkeys(HANDLE_RE.findall(message.text or "")))
    if not handles:
        await message.answer(texts.channels_added([], [], []), reply_markup=main_kb())
        await state.clear()
        return

    await state.clear()
    status = await message.answer(texts.CHANNEL_CHECKING)

    added: list[str] = []
    failed: list[str] = []
    already: list[str] = []

    client = make_client()
    await client.connect()
    try:
        authorized = await client.is_user_authorized()

        async with session_scope() as session:
            user = await get_user(session, message.from_user.id)
            if user is None:
                return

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
                if own_count >= MAX_OWN_CHANNELS:
                    # A cap, because every added channel is collected and
                    # extracted forever after. One user cannot quietly turn
                    # the shared extraction bill into their own.
                    failed.append(f"@{handle} (ліміт {MAX_OWN_CHANNELS})")
                    continue

                channel = await session.scalar(
                    select(Channel).where(Channel.tg_handle.ilike(handle))
                )

                if channel is None:
                    if not authorized:
                        failed.append(f"@{handle}")
                        continue
                    try:
                        entity = await client.get_entity(handle)
                    except FloodWaitError as e:
                        log.warning("flood wait %ss resolving %s", e.seconds, handle)
                        failed.append(f"@{handle}")
                        continue
                    except (ChannelPrivateError, ValueError, RPCError) as e:
                        log.info("cannot resolve %s: %s", handle, e)
                        failed.append(f"@{handle}")
                        continue

                    if not getattr(entity, "broadcast", False):
                        # A group, a user, or a bot -- not a channel.
                        failed.append(f"@{handle}")
                        continue

                    channel = Channel(
                        tg_handle=handle,
                        tg_channel_id=getattr(entity, "id", None),
                        title=getattr(entity, "title", None),
                        is_shared_pack=False,
                        added_by_user_id=user.id,
                        monitoring_method=MTPROTO,
                        # Public channels are readable without joining, so this
                        # is live immediately -- no join, no queue, no risk.
                        status=MONITORED,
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
                    already.append(channel.title or f"@{handle}")
                    continue

                session.add(UserChannel(user_id=user.id, channel_id=channel.id))
                added.append(channel.title or f"@{handle}")
                own_count += 1
    finally:
        await client.disconnect()

    await status.delete()
    await message.answer(texts.channels_added(added, failed, already))
    await render_channels(message, message.from_user.id)


# ----------------------------------------------------------------------
# Removing
# ----------------------------------------------------------------------


@router.callback_query(F.data == "ch:rm")
async def list_removable(callback: CallbackQuery) -> None:
    """Only the user's own channels are removable, not the shared pack."""
    async with session_scope() as session:
        user = await get_user(session, callback.from_user.id)
        if user is None:
            await callback.answer()
            return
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
        texts.BTN_REMOVE_CHANNEL,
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
        name = (channel.title if channel else None) or "канал"

    await callback.message.edit_text(texts.CHANNEL_REMOVED.format(name=name))
    await callback.answer("✅")
