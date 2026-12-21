# Admin guide

Admin ids live in `ADMIN_IDS`. Non-admins get no reply from `/admin` or `adm:` callbacks.

## Grant free access

1. Open `/admin` → Grant free.
2. Send `@username` or a numeric id. Several entries can share one message.
3. Or `/grant @name optional note`.
4. The friend becomes free when they open the bot. You get a join notification.

## Revoke

`/admin` → Revoke free, or `/revoke @name`. Confirm. The user falls back to paid, trial, or expired.

## Users and delete

Users lists 10 per page with filters. Delete asks for Confirm. Payments stay for accounting. A deleted user can start a new trial; pause them if you want to block.

## Stats and health

Stats shows funnel counts, spend, feedback, and recent comments. System health shows monitor connection, last collect/extract/digest, today's spend vs budget, and failed channels.

## Alerts

You are notified when a user says they do not need the bot, goes silent, pays for the first time, or the pipeline hits budget / monitor / backlog problems.
