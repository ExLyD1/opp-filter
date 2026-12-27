-- How many feedback notes arrived in each category? Message text is not included.
SELECT category, n
FROM analytics.feedback_summary
ORDER BY n DESC;
