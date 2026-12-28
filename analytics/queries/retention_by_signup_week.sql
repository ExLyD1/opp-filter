-- Of users who signed up in a given week, how many were seen again later?
SELECT
    date_trunc('week', created_at) AS signup_week,
    COUNT(*) AS signed_up,
    COUNT(*) FILTER (WHERE last_seen IS NOT NULL AND last_seen > created_at + interval '1 day') AS returned_after_day
FROM analytics.users_safe
GROUP BY 1
ORDER BY 1;
