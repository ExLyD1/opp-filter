"""
Wiring smoke tests.

Cheap checks that catch the failures which only show up at runtime: a bot that
cannot assemble its routers, or an async relationship accessed lazily (which
raises MissingGreenlet rather than silently issuing a second query).
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta

from aiogram import Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage

from oppfilter import digest
from oppfilter.clock import now as clock_now
from oppfilter.models import ACTIVE, User, UserProfile
from tests.factories import make_user
from tests.fakes.telegram import FakeBot

NOW = datetime.now(UTC)


def test_clock_and_factories_are_wired():
    """Phase 0 scaffolding is imported by the existing suite, not only by fake tests."""
    user = make_user(telegram_id=4242)
    bot = FakeBot()
    assert user.telegram_id == 4242
    assert clock_now().tzinfo is not None
    assert bot.texts == []


def test_every_module_imports():
    """A typo in a rarely-taken branch still breaks the import."""
    import oppfilter.collector
    import oppfilter.digest
    import oppfilter.extractor
    import oppfilter.llm
    import oppfilter.matcher
    import oppfilter.notifier
    import oppfilter.profiles
    import oppfilter.ranker
    import oppfilter.taxonomy
    import oppfilter.texts
    import oppfilter.worker


def test_bot_routers_assemble():
    """
    Duplicate callback filters or a bad router order fail here, not in prod.

    aiogram raises if the same router is included twice or a handler filter is
    malformed.
    """
    from oppfilter.bot import admin, billing, channels, menu, onboarding, user_feedback

    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(admin.router)
    dp.include_router(onboarding.router)
    dp.include_router(channels.router)
    dp.include_router(billing.router)
    dp.include_router(user_feedback.router)
    dp.include_router(menu.router)
    assert len(dp.sub_routers) == 6


def test_main_keyboard_is_persistent_and_complete():
    """
    Every menu label needs a handler, and the keyboard must stay on screen.

    Without is_persistent/resize the keyboard collapses behind the paperclip
    icon, which is exactly the "where are the buttons" problem.
    """
    from oppfilter.bot.common import main_kb
    from oppfilter.i18n import t

    kb = main_kb()
    labels = {b.text for row in kb.keyboard for b in row}
    assert labels == {
        t("BTN_PROFILE", "uk"),
        t("BTN_CHANNELS", "uk"),
        t("BTN_BACKFILL", "uk"),
        t("BTN_NOTIFICATIONS", "uk"),
        t("BTN_BILLING", "uk"),
        t("BTN_SETTINGS", "uk"),
        t("BTN_FEEDBACK", "uk"),
    }
    assert kb.is_persistent is True
    assert kb.resize_keyboard is True


def test_cv_upload_is_handled_in_and_out_of_onboarding():
    """
    Regression: a PDF sent during onboarding fell through silently.

    The bio handler filtered on F.text only, so documents matched nothing and
    the user got no reply at all.
    """
    from oppfilter.bot import onboarding

    handlers = [h.callback.__name__ for h in onboarding.router.message.handlers]
    assert "receive_cv_during_onboarding" in handlers
    assert "receive_cv_anytime" in handlers
    # The in-state handler must be registered before the catch-all, or a CV
    # during onboarding would be treated as a profile update instead.
    assert handlers.index("receive_cv_during_onboarding") < handlers.index(
        "receive_cv_anytime"
    )


async def test_backfill_loads_profile_eagerly(session):
    """
    Regression: run_backfill used to lazy-load `user.profile`.

    Under async SQLAlchemy that raises MissingGreenlet. Reaching the
    entitlement check at all proves the relationship is eagerly loaded.
    """
    user = User(
        telegram_id=2002,
        subscription_status=ACTIVE,
        subscription_until=NOW + timedelta(days=30),
        trial_ends_at=NOW + timedelta(days=30),
        onboarded_at=NOW,
    )
    session.add(user)
    await session.flush()
    session.add(UserProfile(user_id=user.id, interest_tags=["startups"]))
    await session.commit()

    # No posts exist, so this returns 0 without needing a Bot -- but it must
    # get that far without raising.
    assert await digest.run_backfill(None, user.id, 7) == 0


async def test_backfill_skips_lapsed_user(session):
    """A lapsed user must not even reach the shortlist."""
    user = User(
        telegram_id=2003,
        subscription_status="expired",
        trial_ends_at=NOW - timedelta(days=5),
        onboarded_at=NOW,
    )
    session.add(user)
    await session.flush()
    session.add(UserProfile(user_id=user.id, interest_tags=["startups"]))
    await session.commit()

    assert await digest.run_backfill(None, user.id, 7) == 0


async def test_backfill_on_unknown_user_is_a_noop(session):
    assert await digest.run_backfill(None, 999999, 7) == 0


async def test_pack_is_subscribed_by_default(session):
    """
    The pack is on by default, not an offer.

    A new user with zero channels would otherwise receive nothing at all until
    they found a button, which is the worst possible first impression.
    """
    from oppfilter.models import MONITORED, Channel
    from oppfilter.packs import subscribe_to_pack

    session.add_all(
        [
            Channel(tg_handle=f"pack{i}", is_shared_pack=True, status=MONITORED)
            for i in range(3)
        ]
        + [Channel(tg_handle="someones_own", is_shared_pack=False, status=MONITORED)]
    )
    user = User(telegram_id=3001, subscription_status=ACTIVE)
    session.add(user)
    await session.flush()

    total, added = await subscribe_to_pack(session, user.id)
    assert (total, added) == (3, 3)

    # Idempotent: running again adds nothing and never touches non-pack rows.
    total, added = await subscribe_to_pack(session, user.id)
    assert (total, added) == (3, 0)


def test_digest_greeting_matches_the_slot():
    """Three slots a day means a fixed "доброго ранку" is wrong twice."""
    from oppfilter.notifier import digest_header

    assert "ранку" in digest_header(2, 9)
    assert "день" in digest_header(2, 14)
    assert "вечір" in digest_header(2, 20)


def test_scheduler_jobs_are_coroutine_functions():
    """
    Regression: every scheduled job was silently a no-op.

    The jobs were `lambda: _safe(...)` -- sync callables returning a coroutine.
    APScheduler calls such a lambda, gets an un-awaited coroutine back, and
    discards it. The pipeline never ran, and the only evidence was a
    RuntimeWarning buried in the logs. Jobs must be coroutine FUNCTIONS.
    """
    import inspect

    from apscheduler.schedulers.asyncio import AsyncIOScheduler

    import oppfilter.worker as worker

    captured = []

    class _Spy(AsyncIOScheduler):
        def add_job(self, func, *a, **kw):
            captured.append(func)

        def start(self, *a, **kw):
            raise SystemExit  # stop main() before it blocks on the stop event

    original = worker.AsyncIOScheduler
    worker.AsyncIOScheduler = _Spy

    class _FakeMonitor:
        def is_connected(self):
            return True

        async def connect(self):
            return None

        async def disconnect(self):
            return None

        async def is_user_authorized(self):
            return True

        async def get_me(self):
            class _Me:
                id = 1

            return _Me()

    original_make = worker.collector.make_client
    worker.collector.make_client = lambda: _FakeMonitor()
    try:
        asyncio.run(worker.main())
    except SystemExit:
        pass
    finally:
        worker.AsyncIOScheduler = original
        worker.collector.make_client = original_make

    assert len(captured) >= 3
    # collect / extract / digest remain the core jobs; later phases may add more.
    for func in captured:
        assert inspect.iscoroutinefunction(func), f"{func!r} is not awaitable"
