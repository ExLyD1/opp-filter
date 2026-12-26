"""Each user action writes exactly one matching event."""

from datetime import timedelta

from aiogram.fsm.context import FSMContext
from aiogram.fsm.storage.base import StorageKey
from aiogram.fsm.storage.memory import MemoryStorage
from sqlalchemy import func, select

from oppfilter.access import grant_free, revoke_free
from oppfilter.analytics import delete_user_events
from oppfilter.bot.admin import do_grant, hard_delete_user
from oppfilter.bot.billing import on_paid, send_invoice
from oppfilter.bot.channels import AddChannel, add_channels
from oppfilter.bot.menu import feedback, resume_from_pause, run_backfill
from oppfilter.bot.onboarding import choose_language, finish_setup, receive_bio, start
from oppfilter.cancel import cancel_renewal
from oppfilter.checkins import answer_checkin, checkin_job
from oppfilter.clock import now
from oppfilter.digest import run_digests, send_paywalls
from oppfilter.feedback import save_rating
from oppfilter.models import (
    ACTIVE,
    FREE,
    TRIAL,
    Checkin,
    FeedbackForm,
    Match,
    User,
    UserEvent,
)
from tests.clockutil import freeze_clock
from tests.factories import (
    make_analysis,
    make_channel,
    make_payment,
    make_post,
    make_profile,
    make_user,
)
from tests.fakes.telegram import FakeBot, make_callback, make_message
from tests.handler_support import Recorder, patch_replies
from tests.test_billing import _pay


def _state(uid: int) -> FSMContext:
    return FSMContext(
        storage=MemoryStorage(), key=StorageKey(bot_id=1, chat_id=uid, user_id=uid)
    )


async def _count(session, event: str) -> int:
    from oppfilter.db import session_scope

    async with session_scope() as s:
        return int(
            await s.scalar(select(func.count(UserEvent.id)).where(UserEvent.event == event))
            or 0
        )


async def test_start_and_language_each_write_one_event(session, monkeypatch):
    recorder = Recorder()
    patch_replies(monkeypatch, recorder)
    uid = 6401
    await start(make_message(uid, "/start", language_code="en"), _state(uid))
    await choose_language(make_callback(uid, "lang:en", language_code="en"), _state(uid))
    await choose_language(make_callback(uid, "lang:uk", language_code="en"), _state(uid))
    assert await _count(session, "start") == 1
    assert await _count(session, "language_chosen") == 2
    # New users start in Ukrainian, so switching to English is already a change.
    assert await _count(session, "language_changed") == 2


async def test_profile_and_onboarding_events(session, monkeypatch):
    recorder = Recorder()
    patch_replies(monkeypatch, recorder)

    async def fake_parse(session, text, pdf_base64=None):
        return {
            "birth_year": 2006,
            "interest_tags": ["startups"],
            "summary": "student",
            "format_preference": "any",
        }

    monkeypatch.setattr("oppfilter.profiles.parse_profile", fake_parse)
    session.add(make_channel("instpack"))
    await session.commit()
    uid = 6402
    state = _state(uid)
    await start(make_message(uid, "/start", language_code="en"), state)
    await choose_language(make_callback(uid, "lang:en", language_code="en"), state)
    await receive_bio(
        make_message(uid, "I am a student interested in startups and grants."),
        state,
    )
    assert await _count(session, "profile_submitted") == 1
    assert await _count(session, "profile_parsed_ok") == 1
    assert await _count(session, "onboarding_completed") == 1
    assert await _count(session, "trial_started") == 1


async def test_profile_parse_failed_and_birth_asked(session, monkeypatch):
    recorder = Recorder()
    patch_replies(monkeypatch, recorder)

    async def fail_parse(session, text, pdf_base64=None):
        return {}

    monkeypatch.setattr("oppfilter.profiles.parse_profile", fail_parse)
    uid = 6403
    state = _state(uid)
    await start(make_message(uid, "/start"), state)
    await choose_language(make_callback(uid, "lang:en"), state)
    await receive_bio(make_message(uid, "I am a student interested in startups."), state)
    assert await _count(session, "profile_parse_failed") == 1

    async def no_birth(session, text, pdf_base64=None):
        return {
            "interest_tags": ["startups"],
            "summary": "student",
            "format_preference": "any",
        }

    monkeypatch.setattr("oppfilter.profiles.parse_profile", no_birth)
    uid = 6404
    state = _state(uid)
    await start(make_message(uid, "/start"), state)
    await choose_language(make_callback(uid, "lang:en"), state)
    await receive_bio(make_message(uid, "I am a student interested in startups."), state)
    assert await _count(session, "birth_asked") == 1


async def test_digest_paywall_feedback_and_form_events(session, monkeypatch):
    recorder = Recorder()
    patch_replies(monkeypatch, recorder)
    frozen = now().replace(hour=8, minute=5, second=0, microsecond=0)
    freeze_clock(monkeypatch, frozen)
    monkeypatch.setattr("oppfilter.notifier.SECONDS_BETWEEN_MESSAGES", 0)
    channel = make_channel("instdig")
    session.add(channel)
    await session.flush()
    post = make_post(channel.id, posted_at=frozen)
    session.add(post)
    await session.flush()
    session.add(make_analysis(post.id))
    user = make_user(telegram_id=6405, status=FREE, at=frozen)
    user.tz = "UTC"
    user.digest_hours = [8]
    session.add(user)
    await session.flush()
    session.add(make_profile(user.id))
    from oppfilter.models import UserChannel

    session.add(UserChannel(user_id=user.id, channel_id=channel.id))
    expired = make_user(telegram_id=6406, status=TRIAL, at=frozen - timedelta(days=8))
    expired.trial_ends_at = frozen - timedelta(hours=1)
    session.add(expired)
    await session.flush()
    session.add(make_profile(expired.id))
    await session.commit()

    await run_digests(FakeBot())
    assert await _count(session, "digest_sent") == 1
    assert await _count(session, "first_digest_sent") == 1
    await send_paywalls(FakeBot())
    await send_paywalls(FakeBot())
    assert await _count(session, "paywall_shown") == 1
    assert await _count(session, "trial_ended") == 1

    from oppfilter.db import session_scope

    async with session_scope() as s:
        match_post = await s.scalar(select(Match.post_id).where(Match.user_id == user.id))
    await feedback(make_callback(6405, f"fb:{match_post}:up"))
    assert await _count(session, "card_feedback") == 1

    form_user = make_user(telegram_id=6407, status=FREE, at=frozen - timedelta(days=14))
    session.add(form_user)
    await session.flush()
    session.add(make_profile(form_user.id))
    session.add(FeedbackForm(user_id=form_user.id, sent_at=frozen))
    await session.commit()
    async with session_scope() as s:
        db_user = await s.scalar(select(User).where(User.telegram_id == 6407))
        await save_rating(s, db_user, 5, None)
    assert await _count(session, "rating_submitted") == 1


async def test_checkin_pause_resume_events(session, monkeypatch):
    frozen = now().replace(hour=12, minute=0, second=0, microsecond=0)
    freeze_clock(monkeypatch, frozen)
    user = make_user(telegram_id=6408, status=FREE, at=frozen - timedelta(days=7))
    user.tz = "UTC"
    session.add(user)
    await session.flush()
    session.add(make_profile(user.id))
    await session.commit()
    await checkin_job(FakeBot())
    await checkin_job(FakeBot())
    assert await _count(session, "checkin_sent") == 1
    from oppfilter.db import session_scope

    async with session_scope() as s:
        db_user = await s.scalar(select(User).where(User.telegram_id == 6408))
        await answer_checkin(s, db_user, "no", FakeBot())
    assert await _count(session, "checkin_answered") == 1
    assert await _count(session, "paused") == 1
    recorder = Recorder()
    patch_replies(monkeypatch, recorder)
    await resume_from_pause(make_callback(6408, "pause:resume"))
    assert await _count(session, "resumed") == 1


async def test_billing_grant_channel_backfill_delete_events(session, monkeypatch):
    recorder = Recorder()
    patch_replies(monkeypatch, recorder)
    user = make_user(telegram_id=6409, status=TRIAL)
    session.add(user)
    await session.flush()
    session.add(make_profile(user.id))
    session.add(
        make_payment(
            user.id, charge_id="inst_pay", telegram_user_id=6409, is_recurring=True
        )
    )
    await session.commit()

    from types import SimpleNamespace

    invoice_bot = FakeBot()
    cb = SimpleNamespace(
        data="buy:month",
        from_user=make_callback(6409, "buy:month").from_user,
        bot=invoice_bot,
        message=SimpleNamespace(answer=make_message(6409, "x").answer),
        answer=None,
    )

    async def _answer(*args, **kwargs):
        return None

    cb.answer = _answer
    recorder_answer = Recorder()

    async def msg_answer(text, **kwargs):
        recorder_answer.add(text, kwargs.get("reply_markup"))
        return SimpleNamespace()

    cb.message.answer = msg_answer
    await send_invoice(cb)
    await send_invoice(cb)
    assert await _count(session, "invoice_opened") == 2

    from unittest.mock import AsyncMock

    from tests.fakes.telegram import _user

    await on_paid(
        SimpleNamespace(
            successful_payment=_pay(telegram_payment_charge_id="inst_paid"),
            from_user=_user(6409),
            answer=AsyncMock(),
            bot=FakeBot(),
        )
    )
    assert await _count(session, "payment_succeeded") == 1

    from oppfilter.db import session_scope

    async with session_scope() as s:
        db_user = await s.scalar(select(User).where(User.telegram_id == 6409))
        db_user.subscription_status = ACTIVE
        await cancel_renewal(s, FakeBot(), db_user)
    assert await _count(session, "subscription_canceled") == 1

    monkeypatch.setenv("ADMIN_IDS", "1")
    from oppfilter.config import get_settings

    get_settings.cache_clear()
    await grant_free(session, username="grantmee", telegram_id=6410, by_admin_id=1)
    await session.commit()
    await start(make_message(6410, "/start", username="grantmee"), _state(6410))
    assert await _count(session, "grant_claimed") == 1
    await revoke_free(session, username="grantmee", by_admin_id=1)
    await session.commit()

    admin_msg = make_message(1, "@newfriend")
    await do_grant(admin_msg, _state(1))
    assert await _count(session, "grant_created") >= 1

    adder = make_user(telegram_id=6411, status=FREE)
    session.add(adder)
    await session.commit()
    state = _state(6411)
    await state.set_state(AddChannel.waiting)
    await add_channels(make_message(6411, "@addedchanxx"), state)
    assert await _count(session, "channel_added") == 1

    frozen = now().replace(hour=12)
    freeze_clock(monkeypatch, frozen)
    bf = make_user(telegram_id=6412, status=FREE, at=frozen)
    session.add(bf)
    await session.flush()
    session.add(make_profile(bf.id))
    await session.commit()
    backfill_cb = make_callback(6412, "bf:1")
    await run_backfill(backfill_cb, FakeBot())
    assert await _count(session, "backfill_used") == 1

    victim = make_user(telegram_id=6413, status=FREE)
    session.add(victim)
    await session.flush()
    session.add(make_profile(victim.id))
    await session.commit()
    async with session_scope() as s:
        db_user = await s.scalar(select(User).where(User.telegram_id == 6413))
        await hard_delete_user(s, db_user)
    assert await _count(session, "user_deleted") == 1
    await delete_user_events(session, 6413)
    get_settings.cache_clear()
    assert Checkin is not None
    assert finish_setup is not None
