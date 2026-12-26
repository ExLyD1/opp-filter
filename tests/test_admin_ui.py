"""Readable Ukrainian admin panel: snapshots, periods, cards, gate."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from oppfilter.admin_stats import format_kyiv, render_funnel, render_stats
from oppfilter.bot.admin import IsAdmin, period_kb, stats, user_card
from oppfilter.clock import now
from oppfilter.models import FREE, User, UserProfile
from tests.clockutil import freeze_clock
from tests.fakes.telegram import make_callback, make_message
from tests.handler_support import Recorder, patch_replies

FIXED_NOW = datetime(2026, 12, 26, 18, 16, tzinfo=UTC)  # 20:16 Europe/Kyiv


def test_stats_snapshot_ukrainian_html(monkeypatch):
    freeze_clock(monkeypatch, FIXED_NOW)
    last_collect = FIXED_NOW - timedelta(hours=30)
    data = {
        "window": "week",
        "new_users": 4,
        "onboarded": 3,
        "trials": 2,
        "free": 1,
        "paid": 1,
        "expired": 0,
        "paused": 1,
        "digests": 5,
        "cards": 12,
        "feedback_up": 3,
        "feedback_down": 1,
        "feedback_applied": 2,
        "avg_rating": 4.5,
        "channels_total": 10,
        "channels_monitored": 8,
        "channels_pending": 1,
        "channels_failed": 1,
        "last_collect": last_collect,
        "spend": 1.25,
        "spend_per_entitled": 0.3125,
        "spend_by_stage": [
            {"stage": "extract", "model": "claude-haiku-4-5", "usd": 0.8},
            {"stage": "rank", "model": "claude-haiku-4-5", "usd": 0.3},
            {"stage": "profile", "model": "claude-haiku-4-5", "usd": 0.15},
        ],
        "mrr_stars": 199,
        "mrr_usd": 1.791,
        "comments": ["більше <грантів>"],
    }
    text = render_stats(data)
    assert "key=" not in text
    assert "window=" not in text
    assert "👥 <b>Користувачі</b>" in text
    assert "нові: 4" in text
    assert "пройшли онбординг: 3" in text
    assert "у пробному періоді: 2" in text
    assert "безкоштовні: 1" in text
    assert "платні: 1" in text
    assert "на паузі: 1" in text
    assert "📬 <b>Дайджести</b>" in text
    assert "середня оцінка: 4.50" in text
    assert "📡 <b>Канали</b>" in text
    assert "під моніторингом: 8" in text
    assert "⚠️" in text
    assert "Збір давно не запускався" in text
    assert "💰 <b>Витрати</b>" in text
    assert "extract / claude-haiku-4-5" in text
    assert "⭐ <b>Дохід</b>" in text
    assert "199 Stars" in text
    assert "більше &lt;грантів&gt;" in text
    assert format_kyiv(FIXED_NOW) == "26 груд 2026, 20:16"


def test_funnel_snapshot():
    text = render_funnel(
        {
            "steps": [
                "start",
                "profile_submitted",
                "onboarding_completed",
                "first_digest_sent",
                "trial_ended",
                "payment_succeeded",
            ],
            "counts": {
                "start": 10,
                "profile_submitted": 8,
                "onboarding_completed": 6,
                "first_digest_sent": 4,
                "trial_ended": 2,
                "payment_succeeded": 1,
            },
            "conversions": {
                "start": 100.0,
                "profile_submitted": 80.0,
                "onboarding_completed": 75.0,
                "first_digest_sent": 66.7,
                "trial_ended": 50.0,
                "payment_succeeded": 50.0,
            },
        }
    )
    assert "🔽 <b>Воронка</b>" in text
    assert "старт: 10 (100.0%)" in text
    assert "профіль надіслано: 8 (80.0%)" in text
    assert "оплата: 1 (50.0%)" in text
    assert "trial_ended" in text
    assert "7 днів" in text


def test_period_buttons():
    labels = [btn.text for row in period_kb("week").inline_keyboard for btn in row]
    assert labels == ["день", "• тиждень", "місяць", "усе"]
    callbacks = [
        btn.callback_data for row in period_kb("all").inline_keyboard for btn in row
    ]
    assert callbacks == [
        "adm:stats:day",
        "adm:stats:week",
        "adm:stats:month",
        "adm:stats:all",
    ]


async def test_stats_handler_shows_period_selector(session, monkeypatch):
    recorder = Recorder()
    patch_replies(monkeypatch, recorder)
    await stats(make_callback(1, "adm:stats:day"))
    assert any("Статистика" in text for text in recorder.texts)
    labels = recorder.keyboard_labels()
    assert "день" in "".join(labels)
    assert "тиждень" in labels
    assert "місяць" in labels
    assert "усе" in labels


async def test_user_card_ukrainian(session, monkeypatch):
    recorder = Recorder()
    patch_replies(monkeypatch, recorder)
    user = User(
        telegram_id=9301,
        username="carduser",
        lang="uk",
        tz="Europe/Kyiv",
        subscription_status=FREE,
        onboarded_at=now(),
    )
    session.add(user)
    await session.flush()
    session.add(
        UserProfile(user_id=user.id, interest_tags=["startups", "<x>"], birth_year=2006)
    )
    await session.commit()
    await user_card(make_callback(1, f"adm:user:{user.id}"))
    text = recorder.texts[0]
    assert "Картка користувача" in text
    assert "@carduser" in text
    assert "безкоштовний" in text
    assert "&lt;x&gt;" in text
    labels = recorder.keyboard_labels()
    assert "Дати безкоштовний доступ" in labels
    assert "Видалити" in labels
    assert "Назад" in labels
    assert "status=" not in text


async def test_non_admin_gets_nothing():
    filt = IsAdmin()
    assert await filt(make_message(99, "/admin")) is False
    assert await filt(make_callback(99, "adm:stats")) is False
    assert await filt(make_callback(99, "adm:users:0:all")) is False
    assert await filt(make_callback(99, "uf:reply:1")) is False
