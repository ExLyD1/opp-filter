from oppfilter.clock import now
from oppfilter.digest import run_digests
from oppfilter.models import FREE, UserChannel
from oppfilter.translate import ensure_english
from tests.clockutil import freeze_clock
from tests.factories import make_analysis, make_channel, make_post, make_profile, make_user
from tests.fakes.llm import FakeAnthropic
from tests.fakes.telegram import FakeBot


async def _english_ready(session, telegram_id, lang="en"):
    user = make_user(telegram_id=telegram_id, status=FREE, lang=lang)
    user.tz = "UTC"
    user.digest_hours = [8]
    session.add(user)
    await session.flush()
    session.add(make_profile(user.id))
    return user


async def test_translate_once_then_cached(session, monkeypatch):
    from oppfilter.config import get_settings

    get_settings.cache_clear()
    fake = FakeAnthropic()
    monkeypatch.setattr("oppfilter.llm.get_client", lambda: fake)
    frozen = now().replace(hour=8, minute=5, second=0, microsecond=0)
    freeze_clock(monkeypatch, frozen)
    monkeypatch.setattr("oppfilter.notifier.SECONDS_BETWEEN_MESSAGES", 0)
    channel = make_channel()
    session.add(channel)
    await session.flush()
    post = make_post(channel.id, posted_at=frozen)
    session.add(post)
    await session.flush()
    analysis = make_analysis(post.id, description_uk="Опис можливості")
    session.add(analysis)
    user1 = await _english_ready(session, 6301, "en")
    session.add(UserChannel(user_id=user1.id, channel_id=channel.id))
    await session.commit()

    await run_digests(FakeBot())
    assert len(fake.calls_for("translate")) == 1

    user2 = await _english_ready(session, 6302, "en")
    session.add(UserChannel(user_id=user2.id, channel_id=channel.id))
    await session.commit()
    fake.calls.clear()
    await run_digests(FakeBot())
    assert fake.calls_for("translate") == []


async def test_translate_failure_still_sends_card(session, monkeypatch):
    fake = FakeAnthropic()
    fake.fail("translate")
    monkeypatch.setattr("oppfilter.llm.get_client", lambda: fake)
    frozen = now().replace(hour=8, minute=5, second=0, microsecond=0)
    freeze_clock(monkeypatch, frozen)
    monkeypatch.setattr("oppfilter.notifier.SECONDS_BETWEEN_MESSAGES", 0)
    channel = make_channel("trfail")
    session.add(channel)
    await session.flush()
    post = make_post(channel.id, posted_at=frozen)
    session.add(post)
    await session.flush()
    session.add(make_analysis(post.id, description_uk="Опис можливості"))
    user = await _english_ready(session, 6303, "en")
    session.add(UserChannel(user_id=user.id, channel_id=channel.id))
    await session.commit()
    bot = FakeBot()
    await run_digests(bot)
    assert any("Опис" in text or "translation" in text.lower() for text in bot.texts)


async def test_ukrainian_users_never_translate(session, monkeypatch):
    fake = FakeAnthropic()
    monkeypatch.setattr("oppfilter.llm.get_client", lambda: fake)
    frozen = now().replace(hour=8, minute=5, second=0, microsecond=0)
    freeze_clock(monkeypatch, frozen)
    monkeypatch.setattr("oppfilter.notifier.SECONDS_BETWEEN_MESSAGES", 0)
    channel = make_channel("ukchan")
    session.add(channel)
    await session.flush()
    post = make_post(channel.id, posted_at=frozen)
    session.add(post)
    await session.flush()
    session.add(make_analysis(post.id))
    user = await _english_ready(session, 6304, "uk")
    session.add(UserChannel(user_id=user.id, channel_id=channel.id))
    await session.commit()
    await run_digests(FakeBot())
    assert fake.calls_for("translate") == []


async def test_ensure_english_direct(session, monkeypatch):
    fake = FakeAnthropic()
    monkeypatch.setattr("oppfilter.llm.get_client", lambda: fake)
    from oppfilter.models import PostAnalysis

    analysis = PostAnalysis(
        post_id=1,
        is_opportunity=True,
        description_uk="Опис",
        model="claude-haiku-4-5",
        topic_tags=["startups"],
    )
    await ensure_english(session, [analysis])
    assert fake.calls_for("translate")
