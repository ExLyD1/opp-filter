"""Unhandled handler errors: log, record, and answer the user."""

from __future__ import annotations

import logging

from aiogram.types import ErrorEvent

from oppfilter.analytics import track_error
from oppfilter.bot.common import get_user
from oppfilter.db import session_scope
from oppfilter.i18n import t

log = logging.getLogger(__name__)


async def on_handler_error(event: ErrorEvent) -> bool:
    exc = event.exception
    update = event.update
    handler_name = ""
    if event.update is not None:
        handler_name = type(exc).__name__
    telegram_id = None
    user_obj = getattr(update, "event_from_user", None) if update is not None else None
    if user_obj is None and update is not None:
        for attr in ("message", "callback_query", "my_chat_member"):
            part = getattr(update, attr, None)
            if part is not None and getattr(part, "from_user", None) is not None:
                user_obj = part.from_user
                break
    if user_obj is not None:
        telegram_id = user_obj.id

    log.exception("handler error class=%s", type(exc).__name__)

    lang = "uk"
    try:
        async with session_scope() as session:
            user = await get_user(session, telegram_id) if telegram_id else None
            if user is not None:
                lang = user.lang or "uk"
            await track_error(
                session,
                user,
                "handler_error",
                exc_class=type(exc).__name__,
                handler=handler_name or "unknown",
                telegram_id=telegram_id or 0,
            )
    except Exception:
        log.exception("could not record handler_error")

    text = t("HANDLER_ERROR", lang)
    try:
        if update is not None and update.message is not None:
            await update.message.answer(text)
        elif update is not None and update.callback_query is not None:
            callback = update.callback_query
            if callback.message is not None:
                await callback.message.answer(text)
            await callback.answer()
    except Exception:
        log.exception("could not send handler error reply")
    return True
