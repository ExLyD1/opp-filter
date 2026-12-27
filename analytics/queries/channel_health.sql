-- Which channels are monitored, waiting, or failing, and when were they last read?
SELECT handle, status, last_collected
FROM analytics.channels_health
ORDER BY status, handle;
