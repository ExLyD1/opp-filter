-- What share of users who finished onboarding later paid?
WITH onboarded AS (
    SELECT COUNT(DISTINCT user_hash) AS n
    FROM analytics.events
    WHERE name = 'onboarding_completed'
),
paid AS (
    SELECT COUNT(DISTINCT user_hash) AS n
    FROM analytics.events
    WHERE name = 'payment_succeeded'
)
SELECT
    onboarded.n AS onboarded,
    paid.n AS paid,
    CASE WHEN onboarded.n = 0 THEN 0
         ELSE ROUND(100.0 * paid.n / onboarded.n, 1)
    END AS paid_percent
FROM onboarded, paid;
