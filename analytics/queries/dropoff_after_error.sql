-- Users whose last event was an error: the code, and how long ago it happened.
WITH last_event AS (
    SELECT DISTINCT ON (user_hash)
        user_hash,
        name,
        created_at
    FROM analytics.events
    ORDER BY user_hash, created_at DESC
)
SELECT
    user_hash,
    name AS error_code,
    created_at,
    now() - created_at AS ago
FROM last_event
WHERE name IN (
    'profile_failed',
    'profile_parse_failed',
    'cv_unreadable',
    'cv_not_pdf',
    'cv_too_big',
    'paywall_shown',
    'not_entitled_shown',
    'rate_limited',
    'payment_failed',
    'backfill_empty',
    'digest_empty_skipped',
    'handler_error',
    'bot_blocked'
)
ORDER BY created_at DESC;
