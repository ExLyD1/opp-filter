"""Bot entry point: `python -m oppfilter.bot`."""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties

from oppfilter.bot import (
    admin,
    billing,
    channels,
    membership,
    menu,
    onboarding,
    user_feedback,
)
from oppfilter.bot.errors import on_handler_error
from oppfilter.config import get_settings
from oppfilter.fsm_storage import PostgresStorage
from oppfilter.logging_setup import setup_logging
from oppfilter.sentry_setup import init_sentry

log = logging.getLogger(__name__)


async def main() -> None:
    settings = get_settings()
    setup_logging(settings.log_level)
    init_sentry()

    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode="HTML"),
    )
    # In-memory FSM storage is fine: the only stateful flow is onboarding, and
    # a restart mid-onboarding just means the user re-sends their bio.
    dp = Dispatcher(storage=PostgresStorage())

    # Order matters: onboarding owns CommandStart and the FSM states, so it is
    # registered before the catch-all menu handlers. channels owns its own
    # add-channel FSM state, so it comes before menu too.
    dp.include_router(admin.router)
    dp.include_router(onboarding.router)
    dp.include_router(channels.router)
    dp.include_router(billing.router)
    dp.include_router(user_feedback.router)
    dp.include_router(membership.router)
    dp.include_router(menu.router)
    dp.error.register(on_handler_error)

    @dp.update.outer_middleware()
    async def touch_last_seen(handler, event, data):
        user = data.get("event_from_user")
        if user is not None:
            from sqlalchemy import select

            from oppfilter.clock import now
            from oppfilter.db import session_scope
            from oppfilter.models import User

            async with session_scope() as session:
                row = await session.scalar(select(User).where(User.telegram_id == user.id))
                if row is not None:
                    row.last_seen_at = now()
        return await handler(event, data)

    log.info("bot starting")
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
