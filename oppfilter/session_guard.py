"""Fatal Telegram session errors: pause collection and tell admins once."""

from __future__ import annotations

import logging
from datetime import timedelta

from telethon.errors import (
    AuthKeyDuplicatedError,
    AuthKeyUnregisteredError,
    SessionRevokedError,
    UserDeactivatedBanError,
    UserDeactivatedError,
)

from oppfilter.clock import now
from oppfilter.db import session_scope
from oppfilter.models import WorkerState

log = logging.getLogger(__name__)

COLLECT_PAUSED_KEY = "collect_paused"
COLLECT_PAUSE_REASON_KEY = "collect_pause_reason"
COLLECT_PAUSE_NOTICE_KEY = "collect_pause_notice_at"

FATAL_SESSION_ERRORS = (
    AuthKeyDuplicatedError,
    AuthKeyUnregisteredError,
    SessionRevokedError,
    UserDeactivatedError,
    UserDeactivatedBanError,
)

WHY_UK = {
    "AuthKeyDuplicatedError": "сесію використали з двох місць одночасно, і Telegram її анулював",
    "AuthKeyUnregisteredError": "ключ сесії більше не зареєстрований у Telegram",
    "SessionRevokedError": "сесію відкликано",
    "UserDeactivatedError": "акаунт моніторингу деактивовано",
    "UserDeactivatedBanError": "акаунт моніторингу заблоковано",
}


class FatalSessionError(Exception):
    """The monitoring session cannot be used again until an admin replaces it."""

    def __init__(self, cause: BaseException) -> None:
        self.cause = cause
        self.reason = type(cause).__name__
        super().__init__(self.reason)


def is_fatal_session_error(exc: BaseException) -> bool:
    return isinstance(exc, FATAL_SESSION_ERRORS)


def pause_notice(reason: str) -> str:
    why = WHY_UK.get(reason, "сесія моніторингового акаунта більше не дійсна")
    return (
        "⚠️ <b>Збір зупинено</b>\n\n"
        f"Що сталося: моніторингова сесія більше не працює ({reason}).\n"
        f"Чому: {why}.\n\n"
        "Що зробити:\n"
        "1. Зупини worker.\n"
        "2. Увійди знову: <code>python -m scripts.login</code>\n"
        "3. Зроби рядок сесії: <code>python -m scripts.session_tools to-string</code>\n"
        "4. Заміни <code>TG_SESSION_STRING</code> лише на сервісі worker.\n"
        "5. Зроби один redeploy worker."
    )


async def _state_get(session, key: str) -> str | None:
    row = await session.get(WorkerState, key)
    return row.value if row else None


async def _state_set(session, key: str, value: str) -> None:
    row = await session.get(WorkerState, key)
    if row is None:
        session.add(WorkerState(key=key, value=value))
    else:
        row.value = value


async def collection_paused() -> tuple[bool, str]:
    async with session_scope() as session:
        paused = (await _state_get(session, COLLECT_PAUSED_KEY)) == "1"
        reason = (await _state_get(session, COLLECT_PAUSE_REASON_KEY)) or ""
        return paused, reason


async def pause_collection(reason: str) -> None:
    async with session_scope() as session:
        await _state_set(session, COLLECT_PAUSED_KEY, "1")
        await _state_set(session, COLLECT_PAUSE_REASON_KEY, reason)


async def notify_session_paused(bot, reason: str) -> None:
    """Send the Ukrainian fix steps at most once per 24 hours while paused."""
    if bot is None:
        return
    from oppfilter.notify_admin import notify_admins

    await notify_admins(
        bot,
        pause_notice(reason),
        dedup_key=f"session_paused:{reason}",
        min_interval=timedelta(hours=24),
    )
    async with session_scope() as session:
        await _state_set(session, COLLECT_PAUSE_NOTICE_KEY, now().isoformat())


async def handle_fatal_session(exc: BaseException, *, client=None, bot=None) -> str:
    reason = type(exc).__name__
    log.error("fatal monitoring session error: %s", reason)
    if client is not None:
        try:
            await client.disconnect()
        except Exception:
            log.exception("disconnect after fatal session error failed")
    from oppfilter import collector

    await collector.close_client()
    await pause_collection(reason)
    await notify_session_paused(bot, reason)
    return reason


def scrub_error_message(exc: BaseException, *, limit: int = 160) -> str:
    text = str(exc).replace("\n", " ").strip()
    from oppfilter.logging_setup import ANTHROPIC_RE, HEX_RE, TOKEN_RE

    text = TOKEN_RE.sub("[bot-token]", text)
    text = ANTHROPIC_RE.sub("[anthropic-key]", text)
    text = HEX_RE.sub("[hex]", text)
    if len(text) > limit:
        text = text[: limit - 1] + "…"
    return text
