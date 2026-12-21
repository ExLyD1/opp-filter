"""Budget covers every stage; spend script reports cost per entitled user."""

from oppfilter.clock import now
from oppfilter.llm import complete, set_budget_bot
from oppfilter.models import FREE, AiUsage, User, UserProfile
from scripts.spend import _window
from tests.fakes.llm import FakeAnthropic
from tests.fakes.telegram import FakeBot


async def test_shared_budget_stops_rank_profile_translate(session, monkeypatch):
    fake = FakeAnthropic()
    monkeypatch.setattr("oppfilter.llm.get_client", lambda: fake)
    monkeypatch.setenv("DAILY_USD_BUDGET", "0.0001")
    from oppfilter import llm
    from oppfilter.config import get_settings

    get_settings.cache_clear()
    session.add(
        AiUsage(
            day=now().date(),
            stage="extract",
            model="claude-haiku-4-5",
            calls=1,
            items=1,
            tokens_in=10,
            tokens_out=10,
            usd=1.0,
        )
    )
    await session.flush()
    for stage in ("rank", "profile", "translate"):
        result = await complete(
            session, stage=stage, system=stage, content=stage, max_tokens=10
        )
        assert result is None
    assert fake.calls == []
    get_settings.cache_clear()
    llm._settings = get_settings()


async def test_budget_notifies_admins_once_per_day(session, monkeypatch):
    monkeypatch.setenv("ADMIN_IDS", "42")
    monkeypatch.setenv("DAILY_USD_BUDGET", "0.0001")
    from oppfilter import llm
    from oppfilter.config import get_settings
    from oppfilter.notify_admin import reset_dedup

    get_settings.cache_clear()
    llm._settings = get_settings()
    reset_dedup()
    session.add(
        AiUsage(
            day=now().date(),
            stage="rank",
            model="claude-haiku-4-5",
            calls=1,
            items=1,
            tokens_in=10,
            tokens_out=10,
            usd=1.0,
        )
    )
    await session.commit()
    bot = FakeBot()
    set_budget_bot(bot)
    fake = FakeAnthropic()
    monkeypatch.setattr("oppfilter.llm.get_client", lambda: fake)
    await complete(session, stage="rank", system="rank", content="rank", max_tokens=10)
    await complete(
        session, stage="profile", system="profile", content="profile", max_tokens=10
    )
    budget_msgs = [t for t in bot.texts if "budget" in t.lower()]
    assert len(budget_msgs) == 1
    set_budget_bot(None)
    reset_dedup()
    get_settings.cache_clear()
    llm._settings = get_settings()


async def test_spend_window_cost_per_entitled(session):
    user = User(telegram_id=1, subscription_status=FREE, onboarded_at=now())
    session.add(user)
    await session.flush()
    session.add(UserProfile(user_id=user.id, interest_tags=["startups"], birth_year=2006))
    session.add(
        AiUsage(
            day=now().date(),
            stage="rank",
            model="claude-haiku-4-5",
            calls=1,
            items=1,
            tokens_in=10,
            tokens_out=10,
            usd=2.0,
        )
    )
    await session.flush()
    spend, entitled, per = await _window(session, 7)
    assert entitled == 1
    assert spend == 2.0
    assert per == 2.0
    spend30, entitled30, per30 = await _window(session, 30)
    assert entitled30 == 1
    assert per30 == 2.0


async def test_spend_main_prints_cost_per_entitled(session, capsys):
    user = User(telegram_id=2, subscription_status=FREE, onboarded_at=now())
    session.add(user)
    await session.flush()
    session.add(UserProfile(user_id=user.id, interest_tags=["startups"], birth_year=2006))
    session.add(
        AiUsage(
            day=now().date(),
            stage="extract",
            model="claude-haiku-4-5",
            calls=1,
            items=1,
            tokens_in=10,
            tokens_out=10,
            usd=1.5,
        )
    )
    await session.commit()
    from scripts.spend import main

    await main()
    out = capsys.readouterr().out
    assert "last_7d" in out
    assert "last_30d" in out
    assert "cost_per_entitled" in out
