-- AI spend versus Stars revenue. Per-user figures use entitled-style counts.
WITH spend AS (
    SELECT COALESCE(SUM(usd), 0) AS usd FROM analytics.ai_spend
),
revenue AS (
    SELECT COALESCE(SUM(amount_stars), 0) AS stars FROM analytics.payments
),
users AS (
    SELECT COUNT(*) AS n FROM analytics.users_safe WHERE onboarded_at IS NOT NULL
)
SELECT
    spend.usd AS ai_usd,
    revenue.stars AS stars,
    users.n AS onboarded_users,
    CASE WHEN users.n = 0 THEN 0 ELSE spend.usd / users.n END AS usd_per_onboarded_user
FROM spend, revenue, users;
