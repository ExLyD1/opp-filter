# Admin guide

Admin ids live in `ADMIN_IDS`. Non-admins get no reply from `/admin` or `adm:` callbacks. The admin panel is English-only.

## Open the panel

Send `/admin` or `/stats`.

```
Stats        Users
Grant free   Revoke free
Delete user  System health
```

## Grant free access

1. `/admin` → Grant free.
2. Send `@username` or a numeric id. Several entries can share one message.
3. Or `/grant @name optional note`.
4. If the friend has not opened the bot yet, the grant waits. On their `/start` they become `free`, skip trial and paywall, and you get "@name joined with free access".
5. Free users never see a paywall.

## Revoke

`/admin` → Revoke free, or `/revoke @name`. Confirm. The user falls back to an unexpired paid period, then an unexpired trial, otherwise `expired`. Profile and channels stay.

## Users

Users lists 10 per page with filters: All / Trial / Free / Paid / Paused / Expired / Not onboarded. Open a row for grant, revoke, pause, resume, or delete.

## Delete

Delete asks for Confirm. Profile, channels, matches, check-ins, forms, and events cascade. Payments stay for accounting (`user_id` cleared). Active grants are revoked. The confirm text says they can start a new trial; pause instead if you want to block them.

## Stats

Stats shows, for Today / 7d / 30d / All time: new users, onboarded, trials, free, paid, expired, paused, digests, cards, feedback, AI spend total and per entitled user, channel health. The funnel block is:

`start → profile_submitted → onboarding_completed → first_digest_sent → trial_ended → payment_succeeded`

with counts and step conversion %. Completed trial means `trial_ended` while still onboarded. Converted means first payment during the trial or within 7 days after it ended.

## Health and alerts

System health shows monitor connection, last collect/extract/digest, today's spend vs budget, and failed channels.

You are notified when:

- a user says they do not need the bot
- a user goes silent and is paused
- a user blocks the bot
- a first payment arrives
- the daily AI budget trips (once per day)
- the monitor, backlog, or failed-channel thresholds fire
- a job fails 3 ticks in a row

## Pause vs delete

Paused users receive no digests and cost no ranker calls. Resume is on the pause message and in Settings. Prefer pause when you may want them back.
