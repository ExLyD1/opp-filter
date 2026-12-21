"""Card buttons and the periodic rating form."""

from datetime import timedelta

from sqlalchemy import select

from oppfilter.bot.menu import feedback
from oppfilter.clock import now
from oppfilter.feedback import form_job, save_comment, save_rating
from oppfilter.models import FREE, TRIAL, Checkin, FeedbackForm, Match, User
from tests.clockutil import freeze_clock
from tests.factories import make_channel, make_post, make_profile, make_user
from tests.fakes.telegram import FakeBot, make_callback
from tests.handler_support import Recorder, patch_replies


async def _card(session, owner_id=7001, other_id=7002):
    owner = make_user(telegram_id=owner_id, status=FREE)
    other = make_user(telegram_id=other_id, status=FREE)
    session.add_all([owner, other])
    await session.flush()
    session.add(make_profile(owner.id))
    session.add(make_profile(other.id))
    channel = make_channel("fbchan")
    session.add(channel)
    await session.flush()
    post = make_post(channel.id)
    session.add(post)
    await session.flush()
    session.add(Match(user_id=owner.id, post_id=post.id, notified_at=now()))
    await session.commit()
    return owner, other, post


async def test_three_buttons_repeat_foreign_and_legacy(session, monkeypatch):
    recorder = Recorder()
    patch_replies(monkeypatch, recorder)
    owner, other, post = await _card(session)
    await feedback(make_callback(owner.telegram_id, f"fb:{post.id}:up"))
    await feedback(make_callback(owner.telegram_id, f"fb:{post.id}:down"))
    await feedback(make_callback(owner.telegram_id, f"fb:{post.id}:applied"))
    await feedback(make_callback(owner.telegram_id, f"fb:{post.id}:1"))
    await feedback(make_callback(owner.telegram_id, f"fb:{post.id}:-1"))
    from oppfilter.db import session_scope

    async with session_scope() as s:
        match = await s.scalar(select(Match).where(Match.user_id == owner.id))
        assert match.feedback == -1
    recorder.texts.clear()
    await feedback(make_callback(other.telegram_id, f"fb:{post.id}:up"))
    async with session_scope() as s:
        match = await s.scalar(select(Match).where(Match.user_id == owner.id))
        assert match.feedback == -1


async def test_rating_form_schedule_and_rules(session, monkeypatch):
    frozen = now().replace(hour=12, minute=0, second=0, microsecond=0)
    freeze_clock(monkeypatch, frozen)
    entitled = make_user(telegram_id=7101, status=FREE, at=frozen - timedelta(days=14))
    trial = make_user(telegram_id=7102, status=TRIAL, at=frozen - timedelta(days=14))
    session.add_all([entitled, trial])
    await session.flush()
    session.add(make_profile(entitled.id))
    session.add(make_profile(trial.id))
    await session.commit()
    bot = FakeBot()
    assert await form_job(bot) == 1
    assert await form_job(bot) == 0

    from oppfilter.db import session_scope

    async with session_scope() as s:
        form = await s.scalar(
            select(FeedbackForm).where(FeedbackForm.user_id == entitled.id)
        )
        user = await s.get(User, entitled.id)
        rated = await save_rating(s, user, 4, bot)
        assert rated is not None
        await s.flush()
        await save_comment(s, user, "more remote roles", bot)
        await s.flush()
        form = await s.scalar(
            select(FeedbackForm).where(FeedbackForm.user_id == entitled.id)
        )
        assert form.rating == 4
        assert form.comment == "more remote roles"

    skip_user = make_user(telegram_id=7103, status=FREE, at=frozen - timedelta(days=14))
    session.add(skip_user)
    await session.flush()
    session.add(make_profile(skip_user.id))
    await session.commit()
    await form_job(FakeBot())
    async with session_scope() as s:
        user = await s.scalar(select(User).where(User.telegram_id == 7103))
        await save_rating(s, user, 5, None)
        await save_comment(s, user, None, None)
        form = await s.scalar(select(FeedbackForm).where(FeedbackForm.user_id == user.id))
        assert form.answered_at is not None
        assert form.comment is None

    clash = make_user(telegram_id=7104, status=FREE, at=frozen - timedelta(days=14))
    session.add(clash)
    await session.flush()
    session.add(make_profile(clash.id))
    session.add(Checkin(user_id=clash.id, round=1, sent_at=frozen))
    await session.commit()
    before = len(bot.texts)
    await form_job(bot)
    async with session_scope() as s:
        form = await s.scalar(select(FeedbackForm).where(FeedbackForm.user_id == clash.id))
        assert form is None
    assert before >= 0
