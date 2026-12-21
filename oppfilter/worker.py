"""
The background worker: collect -> extract -> match -> rank -> deliver.

One process, one schedule, no Redis. APScheduler is enough here because the
work is periodic rather than event-driven, and every job is idempotent: posts
dedup on a unique constraint, extraction skips anything already analysed, and
matches dedup on UNIQUE(user_id, post_id). A missed run costs nothing but a
delay.

`max_instances=1` on every job matters -- two overlapping collector passes
would mean two MTProto clients on one session, which is exactly the kind of
behaviour that gets an account flagged.
"""

from __future__ import annotations

import asyncio
import logging
import signal
from datetime import UTC, datetime

from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from oppfilter import collector, digest, extractor
from oppfilter.config import get_settings

log = logging.getLogger(__name__)
_settings = get_settings()


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )
    # Telethon logs every raw MTProto request at INFO, which drowns everything.
    logging.getLogger("telethon").setLevel(logging.WARNING)


async def _safe(name: str, factory) -> None:
    """
    Run a scheduled job so that one failure never stops the schedule.

    Takes a callable, not a coroutine: building the coroutine at call time
    means it is always awaited exactly once, on the tick it belongs to.
    """
    try:
        await factory()
    except Exception:
        log.exception("scheduled job %s failed", name)


async def main() -> None:
    setup_logging()
    log.info("worker starting")
    from oppfilter.pricing import require_known_model

    require_known_model(_settings.model)

    bot = Bot(token=_settings.bot_token)
    scheduler = AsyncIOScheduler(timezone="UTC")
    monitor = None
    try:
        monitor = collector.make_client()
        await collector.ensure_client(monitor)
    except Exception:
        log.exception("could not open monitoring session at startup")

    # These MUST be coroutine functions. APScheduler awaits a coroutine
    # function it is given, but a plain lambda returning a coroutine is just a
    # sync callable -- it gets called, hands back an un-awaited coroutine, and
    # the scheduler drops it on the floor. That silently turns every job into a
    # no-op, with nothing but a RuntimeWarning to show for it.
    async def collect_job() -> None:
        await _safe("collect", lambda: collector.run_collection(client=monitor, bot=bot))

    async def extract_job() -> None:
        await _safe("extract", extractor.run_extraction)

    async def digest_job() -> None:
        await _safe("digest", lambda: digest.run_digests(bot))

    scheduler.add_job(
        collect_job,
        "interval",
        minutes=_settings.collect_interval_minutes,
        max_instances=1,
        coalesce=True,
        next_run_time=datetime.now(UTC),  # sweep at boot, not in 30 min
        id="collect",
    )

    # Extraction runs more often than digests so that batch submissions have
    # time to come back before a slot fires.
    scheduler.add_job(
        extract_job,
        "interval",
        minutes=20,
        max_instances=1,
        coalesce=True,
        id="extract",
    )

    # Hourly, so each user is served at their own local digest slots without
    # needing a job per user.
    scheduler.add_job(
        digest_job,
        "cron",
        minute=5,
        max_instances=1,
        coalesce=True,
        id="digest",
    )

    scheduler.start()
    log.info(
        "scheduled: collect/%dmin, extract/20min, digest hourly (batch_api=%s)",
        _settings.collect_interval_minutes,
        _settings.use_batch_api,
    )

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)

    try:
        await stop.wait()
    finally:
        log.info("worker stopping")
        scheduler.shutdown(wait=False)
        await collector.close_client()
        if monitor is not None:
            try:
                await monitor.disconnect()
            except Exception:
                log.exception("monitor disconnect failed")
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
