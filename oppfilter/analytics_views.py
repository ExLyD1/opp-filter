"""Read-only analytics views. No usernames, profile text, CV, or Telegram ids."""

from __future__ import annotations

HASH_SQL = "encode(sha256(convert_to({expr}::text, 'UTF8')), 'hex')"

VIEW_STATEMENTS = [
    "CREATE SCHEMA IF NOT EXISTS analytics",
    "REVOKE ALL ON SCHEMA analytics FROM PUBLIC",
    f"""
    CREATE OR REPLACE VIEW analytics.users_safe AS
    SELECT
        {HASH_SQL.format(expr="u.id")} AS user_hash,
        u.lang AS language,
        u.subscription_status AS status,
        u.created_at,
        u.onboarded_at,
        u.last_seen_at AS last_seen,
        u.paused,
        u.tz
    FROM users u
    """,
    f"""
    CREATE OR REPLACE VIEW analytics.events AS
    SELECT
        {HASH_SQL.format(expr="COALESCE(e.user_id, 0)")} AS user_hash,
        e.event AS name,
        e.props,
        e.created_at
    FROM user_events e
    """,
    f"""
    CREATE OR REPLACE VIEW analytics.digests AS
    SELECT
        {HASH_SQL.format(expr="m.user_id")} AS user_hash,
        (m.notified_at AT TIME ZONE 'UTC')::date AS day,
        COUNT(*)::int AS cards
    FROM matches m
    WHERE m.notified_at IS NOT NULL
    GROUP BY 1, 2
    """,
    f"""
    CREATE OR REPLACE VIEW analytics.payments AS
    SELECT
        {HASH_SQL.format(expr="COALESCE(p.user_id, 0)")} AS user_hash,
        p.stars AS amount_stars,
        p.created_at AS paid_at,
        p.period_start,
        p.period_end
    FROM payments p
    """,
    """
    CREATE OR REPLACE VIEW analytics.ai_spend AS
    SELECT day, stage, model, usd
    FROM ai_usage
    """,
    """
    CREATE OR REPLACE VIEW analytics.channels_health AS
    SELECT tg_handle AS handle, status, last_collected_at AS last_collected
    FROM channels
    """,
    """
    CREATE OR REPLACE VIEW analytics.feedback_summary AS
    SELECT category, COUNT(*)::int AS n
    FROM feedback_messages
    GROUP BY category
    """,
    "REVOKE ALL ON ALL TABLES IN SCHEMA analytics FROM PUBLIC",
]

DROP_STATEMENTS = [
    "DROP VIEW IF EXISTS analytics.feedback_summary",
    "DROP VIEW IF EXISTS analytics.channels_health",
    "DROP VIEW IF EXISTS analytics.ai_spend",
    "DROP VIEW IF EXISTS analytics.payments",
    "DROP VIEW IF EXISTS analytics.digests",
    "DROP VIEW IF EXISTS analytics.events",
    "DROP VIEW IF EXISTS analytics.users_safe",
    "DROP SCHEMA IF EXISTS analytics",
]

VIEW_NAMES = (
    "users_safe",
    "events",
    "digests",
    "payments",
    "ai_spend",
    "channels_health",
    "feedback_summary",
)
