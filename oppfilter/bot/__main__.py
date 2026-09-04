"""Bot entry point: `python -m oppfilter.bot`."""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.fsm.storage.memory import MemoryStorage

from oppfilter.bot import billing, channels, menu, onboarding
from oppfilter.config import get_settings

log = logging.getLogger(__name__)


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    settings = get_settings()

    bot = Bot(
        token=settings.bot_token,
        default=DefaultBotProperties(parse_mode="HTML"),
    )
    # In-memory FSM storage is fine: the only stateful flow is onboarding, and
    # a restart mid-onboarding just means the user re-sends their bio.
    dp = Dispatcher(storage=MemoryStorage())

    # Order matters: onboarding owns CommandStart and the FSM states, so it is
    # registered before the catch-all menu handlers. channels owns its own
    # add-channel FSM state, so it comes before menu too.
    dp.include_router(onboarding.router)
    dp.include_router(channels.router)
    dp.include_router(billing.router)
    dp.include_router(menu.router)

    log.info("bot starting")
    await bot.delete_webhook(drop_pending_updates=True)
    await dp.start_polling(bot)


if __name__ == "__main__":
    asyncio.run(main())
