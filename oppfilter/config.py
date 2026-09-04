"""
Configuration, loaded from environment / .env.

Every tunable that affects AI spend or Telegram ban risk lives here rather
than being scattered as module constants, so the two things that can actually
hurt -- the bill and the monitoring account -- are auditable in one place.
"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # --- Telegram: the bot that talks to users (Bot API, ToS-clean) ---
    bot_token: str

    # --- Telegram: the dedicated monitoring account (MTProto) ---
    # NOT the founder's personal account. A ban here breaks the product; a ban
    # on a personal account locks the founder out of their own Telegram.
    tg_api_id: int
    tg_api_hash: str
    session_path: str = "/app/sessions/monitor"

    # --- Anthropic ---
    anthropic_api_key: str
    model: str = "claude-haiku-4-5"

    # --- Database ---
    database_url: str = (
        "postgresql+asyncpg://oppfilter:oppfilter_dev@localhost:5434/oppfilter"
    )

    # --- Admin ---
    # Telegram user ids allowed to run admin commands (comma-separated).
    admin_ids: str = ""

    # ------------------------------------------------------------------
    # Cost controls
    # ------------------------------------------------------------------

    # Posts per extraction call. Higher = the static system prompt is
    # amortised over more posts, but a malformed response costs more. 25 is
    # what the prototype ran happily on.
    extract_batch_size: int = 25

    # Safety cap per channel per collection pass. Stops a newly added channel
    # from dumping months of backlog into the extractor.
    max_messages_per_channel: int = 40

    # Posts shortlisted per user before the ranker call. This is the single
    # biggest driver of per-user cost: the ranker prompt grows linearly with
    # it. 8 in, ~3-5 out after ranking.
    shortlist_size: int = 8

    # Use the Message Batches API (50% cheaper, async, up to 24h turnaround).
    # Correct for daily digests. Set false to debug synchronously.
    use_batch_api: bool = True

    # Hard ceiling on daily extraction spend. The pipeline stops submitting
    # new batches once crossed, so a runaway channel cannot empty the account.
    daily_usd_budget: float = 5.0

    # ------------------------------------------------------------------
    # Telegram safety
    # ------------------------------------------------------------------

    # Join rate is the strongest ban signal there is. User channel requests
    # are queued and drained at this rate rather than joined on demand.
    max_channel_joins_per_day: int = 10
    seconds_between_joins: int = 300

    # How often the collector sweeps monitored channels for new posts.
    collect_interval_minutes: int = 30

    # ------------------------------------------------------------------
    # Product
    # ------------------------------------------------------------------

    trial_days: int = 3
    price_stars_monthly: int = 199
    price_stars_quarterly: int = 499
    # Digest slots are fixed in models.DIGEST_SLOTS (morning/midday/evening,
    # local to the user's tz) and toggled per user in settings.

    @property
    def admin_id_list(self) -> list[int]:
        return [int(x) for x in self.admin_ids.split(",") if x.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
