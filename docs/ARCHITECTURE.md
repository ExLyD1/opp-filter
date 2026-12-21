# Architecture

```
Telegram channels --MTProto--> collector (worker)
        posts --> extractor (Claude, once per post) --> post_analyses
        matcher (SQL age/tags/deadline) --> ranker (Claude, once per user/digest)
        notifier (Bot API) --> user
```

## Processes

| Process | Command | Replicas |
|---|---|---|
| bot | `python -m oppfilter.bot` | 1 |
| worker | `python -m oppfilter.worker` | 1 |
| postgres | Railway plugin | 1 |

## Jobs

| Job | Schedule |
|---|---|
| collect | every `COLLECT_INTERVAL_MINUTES` with ±5 min jitter |
| extract | every 20 min |
| digest | hourly at :05 |
| check-in | hourly at :15 |
| rating form | hourly at :25 |
| alerts | every 30 min |
| analytics retention | daily 03:00 UTC |

## Tables

users, user_profiles, channels, user_channels, posts, post_analyses, matches, payments, access_grants, checkins, user_events, feedback_forms, fsm_state, worker_heartbeat, worker_state, ai_usage.

## Access

`User.is_entitled`: onboarded, not paused, then free > active > trial.
