-- How many days since each user was last seen?
SELECT
    user_hash,
    last_seen,
    EXTRACT(DAY FROM (now() - last_seen))::int AS days_since_last_active
FROM analytics.users_safe
ORDER BY last_seen NULLS FIRST;
