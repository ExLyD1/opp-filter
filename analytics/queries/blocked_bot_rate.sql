-- What share of users blocked the bot?
WITH blocked AS (
    SELECT COUNT(DISTINCT user_hash) AS n
    FROM analytics.events
    WHERE name = 'bot_blocked'
),
users AS (
    SELECT COUNT(*) AS n FROM analytics.users_safe
)
SELECT
    blocked.n AS blocked_users,
    users.n AS users,
    CASE WHEN users.n = 0 THEN 0
         ELSE ROUND(100.0 * blocked.n / users.n, 1)
    END AS blocked_percent
FROM blocked, users;
