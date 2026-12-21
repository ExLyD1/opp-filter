# Security review

Date: 2026-12-21

## Secrets

- `.env`, `tdata/`, `sessions/`, `*.session`, `.env.monitor`, `.session-string` are gitignored.
- `git ls-files` secret path check is empty in this checkout.
- Logging redacts bot-token shape, `sk-ant-` keys, and long hex strings.
- Docker image does not copy secrets; `.dockerignore` excludes them.

## Admin

- `IsAdmin` re-checks `from_user.id` on every message and callback.
- Non-admins get no response.
- Delete and revoke require confirm.

## SQL

Queries use SQLAlchemy bound parameters. No f-string SQL in product code.

## HTML

Cards, titles, usernames, and profile text go through `escape_html`.

## Prompt injection

Extraction and profile prompts treat user/channel text as data. Tags are whitelist-validated.

## PII

`user_events` stores telegram_id and non-PII props. `/delete_me` removes events except `user_deleted`. Payments are anonymized (`user_id` SET NULL).

## Rate limits

Collector FloodWait/backoff, 20 channel additions per user per hour, digest pacing.

## Dependencies

`pip-audit` was not available in this environment; recorded as not run.
