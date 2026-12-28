-- How many distinct users reached each funnel step?
SELECT name AS step, COUNT(DISTINCT user_hash) AS users
FROM analytics.events
WHERE name IN (
    'start',
    'profile_submitted',
    'onboarding_completed',
    'first_digest_sent',
    'trial_ended',
    'payment_succeeded'
)
GROUP BY name
ORDER BY users DESC;
