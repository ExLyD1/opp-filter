# Architecture

```
Telegram channels --MTProto (read-only)--> collector [worker]
        posts
          --> extractor (Claude, ONCE PER POST) --> post_analyses
          --> matcher (SQL: entitlement, age, tags, deadline, format)
          --> ranker (Claude, once per entitled user per digest with a shortlist)
          --> translate (Claude, once per post for English cards)
          --> notifier (Bot API) --> user

User <--> bot [aiogram polling]
            onboarding, menu, billing, admin, check-in answers, feedback

Postgres
  users, profiles, channels, posts, analyses, matches, payments,
  grants, checkins, events, forms, fsm, heartbeat, ai_usage
```

## Data flow

1. The worker collector reads public channels without joining and stores new `posts`.
2. The extractor writes one `post_analyses` row per post, shared by every user.
3. At each user's local digest hour the matcher builds a free SQL shortlist. Age checks fail closed, including users known only by birth year.
4. The ranker spends one call only when the shortlist is non-empty and `User.is_entitled(now)` is true.
5. English cards reuse `description_en`, translating missing descriptions in one batched call.
6. Matches are unique on `(user_id, post_id)`, so a post is never sent twice.

## Access

`User.is_entitled(now)` is the single gate:

- `onboarded_at` is set
- profile exists and has interest tags
- not paused
- then `free` > `active` (`subscription_until > now`) > `trial` (`trial_ends_at > now`)

Digest, backfill, check-in, rating form, and stats all load `profile` and use this definition. Callers that forget to load `profile` fail closed.

## Processes

| Process | Command | Replicas | Holds |
|---|---|---|---|
| bot | `python -m oppfilter.bot` | 1 | Bot API polling, FSM in Postgres |
| worker | `python -m oppfilter.worker` | 1 | MTProto session, APScheduler |
| postgres | Railway plugin | 1 | all product data |

Two bot replicas cause Telegram 409 conflicts. Two workers on one auth key get the monitoring account banned.

The worker takes a Postgres session-level advisory lock before it touches Telegram. A second worker logs that another worker is active, stands by, and retries every 60 seconds. It does not exit. On a fatal session error the collector disconnects, pauses collection in `worker_state`, and does not retry.

The Docker image default command is `python -m oppfilter.bot`. The worker service must set `python -m oppfilter.worker`.

## Jobs and schedules

| Job | Schedule | Process |
|---|---|---|
| collect | every `COLLECT_INTERVAL_MINUTES` with ±5 min jitter | worker |
| extract | every 20 min | worker |
| digest + paywall | hourly at :05 | worker |
| check-in | hourly at :15 | worker |
| rating form | hourly at :25 | worker |
| health alerts | every 30 min | worker |
| analytics retention | daily 03:00 UTC | worker |

Check-ins run only for entitled `free` and `active` users, between 09:00 and 21:00 local time, and never in quiet hours. Trial users are not checked in. Paid users who say No or go silent keep delivery until `subscription_until` when `CHECKIN_PAID_BEHAVIOR=keep_until_period_end`.

## Tables

| Table | Role |
|---|---|
| `users` | identity, lang, tz, access, pause, digest hours |
| `user_profiles` | birth year/date, tags, CV summary |
| `channels` / `user_channels` | shared pack and per-user sources |
| `posts` / `post_analyses` | raw text and one extraction per post |
| `matches` | delivered cards, feedback, applied |
| `payments` | Stars charges; survive user deletion |
| `access_grants` | admin free access |
| `checkins` | weekly state machine |
| `user_events` | funnel and friction codes, no message or CV text |
| `feedback_forms` | periodic 1–5 rating |
| `feedback_messages` | user notes from the feedback menu |
| `fsm_state` | onboarding survives redeploy |
| `worker_heartbeat` | last ok / error per job |
| `worker_state` | key/value flags, including a paused collect job |
| `ai_usage` | tokens and USD per stage per day |
| `analytics.*` views | hashed ids and counts for Metabase; no usernames, Telegram ids, profile text, CV, or feedback text |

## Language

New users get `lang=uk` regardless of Telegram `language_code`. `/start` still shows the language picker, Ukrainian first. If the picker is ignored, onboarding continues in Ukrainian. uk and en catalogs stay in sync; `tests/test_i18n.py` fails if a key exists in only one catalog. See `docs/I18N.md`.

## Analytics

`user_events.props` stores codes, counts, and ids only. Unhandled handler errors become `handler_error` and the user gets a short friendly message. Optional Sentry starts only when `SENTRY_DSN` is set. Metabase reads schema `analytics` through role `metabase_ro`. Setup is in `docs/ANALYTICS.md`.

## Cost controls

Extraction is per post, not per user. Rank/profile/translate share `DAILY_USD_BUDGET`. `make spend` reports cost per entitled user for 7 and 30 days.
