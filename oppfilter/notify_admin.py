"""Send a message to every admin. Dedup is optional and clock-aware."""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from aiogram.exceptions import TelegramRetryAfter

from oppfilter.clock import now
from oppfilter.config import get_settings

log = logging.getLogger(__name__)

_last_sent: dict[str, object] = {}


async def notify_admins(
    bot,
    text: str,
    buttons=None,
    dedup_key: str | None = None,
    min_interval: timedelta | None = None,
) -> int:
    settings = get_settings()
    if dedup_key:
        interval = min_interval if min_interval is not None else timedelta(hours=6)
        prev = _last_sent.get(dedup_key)
        if prev is not None and now() - prev < interval:  # type: ignore[operator]
            return 0
    sent = 0
    kwargs = {}
    if buttons is not None:
        kwargs["reply_markup"] = buttons
    for admin_id in settings.admin_id_list:
        for _attempt in range(2):
            try:
                await bot.send_message(admin_id, text, **kwargs)
                sent += 1
                break
            except TelegramRetryAfter as exc:
                log.warning("admin flood control: sleeping %ss", exc.retry_after)
                await asyncio.sleep(exc.retry_after)
            except Exception:
                log.exception("admin notify failed for one recipient")
                break
    if dedup_key and sent:
        _last_sent[dedup_key] = now()
    return sent


def reset_dedup() -> None:
    _last_sent.clear()
