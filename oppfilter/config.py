"""
Configuration, loaded from environment / .env.

Every tunable that affects AI spend or Telegram ban risk lives here rather
than being scattered as module constants, so the two things that can actually
hurt -- the bill and the monitoring account -- are auditable in one place.
"""

from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # Telegram: the bot that talks to users (Bot API, ToS-clean)
    bot_token: str

    # Telegram: the dedicated monitoring account (MTProto)
    # NOT the founder's personal account. A ban here breaks the product; a ban
    # on a personal account locks the founder out of their own Telegram.
    tg_api_id: int
    tg_api_hash: str
    session_path: str = "/app/sessions/monitor"
    tg_session_string: str = ""
    tg_device_model: str = ""
    tg_system_version: str = ""
    tg_app_version: str = ""
    tg_lang_code: str = ""
    tg_system_lang_code: str = ""
    personal_tg_ids: str = ""

    # Anthropic
    anthropic_api_key: str
    model: str = "claude-haiku-4-5"
    extract_model: str = ""
    rank_model: str = ""
    profile_model: str = ""

    # Database
    database_url: str = (
        "postgresql+asyncpg://oppfilter:oppfilter_dev@localhost:5434/oppfilter"
    )

    # Admin
    # Telegram user ids allowed to run admin commands (comma-separated).
    admin_ids: str = ""

    # ------------------------------------------------------------------
    # Cost controls
    # ------------------------------------------------------------------

    extract_batch_size: int = 25
    max_messages_per_channel: int = 40
    shortlist_size: int = 8
    use_batch_api: bool = True
    daily_usd_budget: float = 5.0
    extract_sync_fresh_minutes: int = 0

    # ------------------------------------------------------------------
    # Telegram safety
    # ------------------------------------------------------------------

    max_channel_joins_per_day: int = 10
    seconds_between_joins: int = 300
    collect_interval_minutes: int = 60
    seconds_between_channel_reads_min: float = 1.5
    seconds_between_channel_reads_max: float = 4.0
    soft_channel_alert_threshold: int = 400

    # ------------------------------------------------------------------
    # Product
    # ------------------------------------------------------------------

    trial_days: int = 7
    price_stars_monthly: int = 199
    # Kept so existing .env files still parse; the quarterly plan is gone from the UI.
    price_stars_quarterly: int = 499
    default_lang: str = "uk"
    default_digest_hours: str = "8,20"
    checkin_interval_days: int = 7
    checkin_reminder_after_days: int = 3
    checkin_grace_days: int = 3
    checkin_paid_behavior: str = "keep_until_period_end"
    feedback_form_interval_days: int = 14
    log_level: str = "INFO"
    sentry_dsn: str = ""

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalize_database_url(cls, value: object) -> object:
        if not isinstance(value, str):
            return value
        if value.startswith("postgres://"):
            return "postgresql+asyncpg://" + value[len("postgres://") :]
        if value.startswith("postgresql://"):
            return "postgresql+asyncpg://" + value[len("postgresql://") :]
        return value

    @property
    def admin_id_list(self) -> list[int]:
        return [int(x) for x in self.admin_ids.split(",") if x.strip()]

    @property
    def personal_tg_id_list(self) -> list[int]:
        return [int(x) for x in self.personal_tg_ids.split(",") if x.strip()]

    @property
    def default_digest_hour_list(self) -> list[int]:
        return [int(x) for x in self.default_digest_hours.split(",") if x.strip()]

    def stage_model(self, stage: str) -> str:
        mapping = {
            "extract": self.extract_model,
            "rank": self.rank_model,
            "profile": self.profile_model,
            "translate": self.extract_model,
        }
        return mapping.get(stage) or self.model


@lru_cache
def get_settings() -> Settings:
    return Settings()
