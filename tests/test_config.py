"""Settings load from the four mandatory secrets and expose spec defaults."""

from __future__ import annotations

from oppfilter.config import Settings, get_settings


def test_settings_loads_with_only_mandatory_secrets(monkeypatch):
    get_settings.cache_clear()
    monkeypatch.delenv("TRIAL_DAYS", raising=False)
    s = Settings(
        bot_token="123456:token",
        tg_api_id=2040,
        tg_api_hash="hash",
        anthropic_api_key="key",
        _env_file=None,
    )
    assert s.trial_days == 7
    assert s.default_lang == "uk"
    assert s.checkin_interval_days == 7
    assert s.checkin_reminder_after_days == 3
    assert s.checkin_grace_days == 3
    assert s.feedback_form_interval_days == 14
    assert s.default_digest_hours == "8,20"
    assert s.default_digest_hour_list == [8, 20]
    assert s.collect_interval_minutes == 60
    assert s.seconds_between_channel_reads_min == 1.5
    assert s.seconds_between_channel_reads_max == 4.0
    assert s.soft_channel_alert_threshold == 400
    assert s.price_stars_monthly == 199
    assert s.price_stars_quarterly == 499
    assert s.tg_session_string == ""
    assert s.checkin_paid_behavior == "keep_until_period_end"
    assert s.extract_sync_fresh_minutes == 0
    get_settings.cache_clear()


def test_database_url_normalizes_railway_schemes():
    s = Settings(
        bot_token="t",
        tg_api_id=1,
        tg_api_hash="h",
        anthropic_api_key="k",
        database_url="postgres://u:p@host:5432/db",
        _env_file=None,
    )
    assert s.database_url.startswith("postgresql+asyncpg://")
    s2 = Settings(
        bot_token="t",
        tg_api_id=1,
        tg_api_hash="h",
        anthropic_api_key="k",
        database_url="postgresql://u:p@host:5432/db",
        _env_file=None,
    )
    assert s2.database_url.startswith("postgresql+asyncpg://")
