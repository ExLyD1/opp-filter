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

from aiogram import Bot
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from oppfilter import collector, digest, extractor
from oppfilter.clock import now
from oppfilter.config import get_settings
from oppfilter.heartbeat import mark_error, mark_ok
from oppfilter.logging_setup import setup_logging as configure_logging

log = logging.getLogger(__name__)
_settings = get_settings()
_fail_ticks: dict[str, int] = {}
bot_holder: dict = {}


def setup_logging() -> None:
    configure_logging(_settings.log_level)


async def _safe(name: str, factory) -> None:
    """
    Run a scheduled job so that one failure never stops the schedule.

    Takes a callable, not a coroutine: building the coroutine at call time
    means it is always awaited exactly once, on the tick it belongs to.
    """
    try:
        await factory()
        _fail_ticks[name] = 0
        await mark_ok(name)
    except Exception as exc:
        log.exception("scheduled job %s failed", name)
        _fail_ticks[name] = _fail_ticks.get(name, 0) + 1
        await mark_error(name, str(exc))
        if _fail_ticks[name] >= 3:
            from oppfilter.notify_admin import notify_admins
            from oppfilter.session_guard import scrub_error_message

            await notify_admins(
                bot_holder.get("bot"),
                (
                    f"Job {name} failed {_fail_ticks[name]} ticks in a row: "
                    f"{type(exc).__name__}: {scrub_error_message(exc)}"
                ),
                dedup_key=f"jobfail:{name}",
            )


async def _log_session_and_guard(monitor) -> None:
    source = "string" if _settings.tg_session_string else "file"
    log.info("session source: %s", source)
    me = await monitor.get_me()
    account_id = getattr(me, "id", None)
    personal_ids = _settings.personal_tg_id_list
    matches_personal = account_id in personal_ids if account_id is not None else False
    log.info(
        "telegram account id=%s personal_match=%s",
        account_id,
        matches_personal,
    )
    if matches_personal:
        raise RuntimeError("personal account must not be used for monitoring")


async def main() -> None:
    setup_logging()
    from oppfilter.sentry_setup import init_sentry

    init_sentry()
    log.info("worker starting")
    from oppfilter.pricing import require_known_model
    from oppfilter.session_guard import FatalSessionError, handle_fatal_session
    from oppfilter.worker_lock import WorkerLock

    require_known_model(_settings.model)

    lock = WorkerLock()
    await lock.wait_until_acquired()

    bot = None
    monitor = None
    scheduler = None
    try:
        bot = Bot(token=_settings.bot_token)
        bot_holder["bot"] = bot
        from oppfilter.llm import set_budget_bot

        set_budget_bot(bot)
        scheduler = AsyncIOScheduler(timezone="UTC")
        try:
            monitor = collector.make_client()
            live = await collector.ensure_client(monitor)
            if live is not None:
                await _log_session_and_guard(live)
        except FatalSessionError as exc:
            await handle_fatal_session(exc.cause, client=monitor, bot=bot)
        except RuntimeError:
            log.error("refusing to run monitoring on a personal account")
            await collector.close_client()
            if monitor is not None:
                try:
                    await monitor.disconnect()
                except Exception:
                    log.exception("monitor disconnect failed")
            raise
        except Exception:
            log.exception("could not open monitoring session at startup")

        # These MUST be coroutine functions. APScheduler awaits a coroutine
        # function it is given, but a plain lambda returning a coroutine is just a
        # sync callable -- it gets called, hands back an un-awaited coroutine, and
        # the scheduler drops it on the floor. That silently turns every job into a
        # no-op, with nothing but a RuntimeWarning to show for it.
        async def collect_job() -> None:
            await _safe(
                "collect", lambda: collector.run_collection(client=monitor, bot=bot)
            )

        async def extract_job() -> None:
            await _safe("extract", extractor.run_extraction)

        async def digest_job() -> None:
            await _safe("digest", lambda: digest.run_digests(bot))

        async def checkin_job() -> None:
            from oppfilter.checkins import checkin_job as run_checkins

            await _safe("checkin", lambda: run_checkins(bot))

        async def form_job() -> None:
            from oppfilter.feedback import form_job as run_forms

            await _safe("forms", lambda: run_forms(bot))

        async def alerts_job() -> None:
            from oppfilter.alerts import push_health_alerts

            await _safe("alerts", lambda: push_health_alerts(bot))

        async def retention_job() -> None:
            from oppfilter.analytics import purge_old_events
            from oppfilter.db import session_scope

            async def _purge():
                async with session_scope() as session:
                    await purge_old_events(session)

            await _safe("retention", _purge)

        scheduler.add_job(
            collect_job,
            "interval",
            minutes=_settings.collect_interval_minutes,
            max_instances=1,
            coalesce=True,
            next_run_time=now(),  # sweep at boot, not in 30 min
            jitter=300,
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

        scheduler.add_job(
            checkin_job,
            "cron",
            minute=15,
            max_instances=1,
            coalesce=True,
            id="checkin",
        )
        scheduler.add_job(
            form_job, "cron", minute=25, max_instances=1, coalesce=True, id="forms"
        )
        scheduler.add_job(
            alerts_job,
            "interval",
            minutes=30,
            max_instances=1,
            coalesce=True,
            id="alerts",
        )
        scheduler.add_job(
            retention_job,
            "cron",
            hour=3,
            minute=0,
            max_instances=1,
            coalesce=True,
            id="retention",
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

        await stop.wait()
    finally:
        log.info("worker stopping")
        if scheduler is not None:
            try:
                scheduler.shutdown(wait=False)
            except Exception:
                log.debug("scheduler already stopped")
        await collector.close_client()
        if monitor is not None:
            try:
                await monitor.disconnect()
            except Exception:
                log.exception("monitor disconnect failed")
        if bot is not None:
            await bot.session.close()
        await lock.release()


if __name__ == "__main__":
    asyncio.run(main())
