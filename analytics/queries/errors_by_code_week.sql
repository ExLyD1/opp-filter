-- How many error events of each code happened in each week?
SELECT
    date_trunc('week', created_at) AS week,
    name AS error_code,
    COUNT(*) AS events
FROM analytics.events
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
GROUP BY 1, 2
ORDER BY 1 DESC, 3 DESC;
