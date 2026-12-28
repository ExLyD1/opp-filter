"""Track when a user blocks or unblocks the bot."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.types import ChatMemberUpdated

from oppfilter.analytics import track
from oppfilter.bot.common import get_user
from oppfilter.db import session_scope

router = Router()

_BLOCKED = {"kicked", "left"}
_OPEN = {"member", "restricted"}


@router.my_chat_member(F.chat.type == "private")
async def on_my_chat_member(event: ChatMemberUpdated) -> None:
    new_status = getattr(event.new_chat_member, "status", None)
    old_status = getattr(event.old_chat_member, "status", None)
    telegram_id = event.from_user.id if event.from_user is not None else event.chat.id
    async with session_scope() as session:
        user = await get_user(session, telegram_id)
        if user is None:
            return
        if new_status in _BLOCKED and old_status not in _BLOCKED:
            user.bot_blocked = True
            await track(session, user, "bot_blocked")
        elif new_status in _OPEN and (user.bot_blocked or old_status in _BLOCKED):
            user.bot_blocked = False
            await track(session, user, "bot_unblocked")
