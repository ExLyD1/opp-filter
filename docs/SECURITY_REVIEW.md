# Security review

Date: 2026-12-21
Scope: `oppfilter/`, `scripts/`, `docs/`, deploy files. Secrets were not printed.

## Secrets in repo / history / logs / images

| Check | Evidence |
|---|---|
| Ignore rules | `.gitignore` lists `.env`, `.env.monitor`, `.session-string`, `tdata/`, `sessions/`, `*.session`, `*.session-journal`, `run.log` |
| Tracked files | `git ls-files \| grep -Ei "\.env$\|tdata\|\.session\|sessions/"` is empty |
| Log redaction | `oppfilter/logging_setup.py` `RedactFilter` masks bot-token shape, `sk-ant-` keys, and 64+ hex strings. Test: `tests/test_logging_redact.py` |
| Image | `.dockerignore` excludes `.env`, `tdata/`, `sessions/`, `*.session`, tests |
| Env checker | `scripts/check_env.py` prints PASS/FAIL per name and never prints values |

History scan in M0.1 found no committed secret files. Owner still runs H8 on the machine that holds the real files.

## Admin endpoints (callback forgery, replay)

- `oppfilter/bot/admin.py` `IsAdmin` re-checks `from_user.id` against `ADMIN_IDS` on every message and callback (`router.message.filter` / `router.callback_query.filter`).
- Non-admins get no response. Tests: `tests/test_admin.py` `test_non_admin_filter_rejects`.
- Delete and revoke require a confirm callback (`adm:dx:`, revoke confirm).
- Card feedback checks that `callback.from_user.id` owns the match. Test: `tests/test_feedback.py` `test_three_buttons_repeat_foreign_and_legacy`.

## SQL injection

- Product queries use SQLAlchemy `select()` / bound parameters.
- Repo search for f-string SQL (`execute(f`, `text(f`, `f"SELECT`) in `oppfilter/` returned no matches.
- The only raw SQL is the reviewed Alembic rewrite in `migrations/versions/a99rest_remaining_tables.py` (`UPDATE users SET digest_hours = ARRAY[8,20] WHERE digest_hours = ARRAY[9,14,20]`), which contains no user input.

## HTML injection

- `oppfilter/escaping.py` `escape_html` is applied in `oppfilter/notifier.py` `render_card` (title, kind, location, eligibility, description, why) and in `oppfilter/texts.py` profile/channel strings.
- Channel list rendering: `texts.channels_list` escapes each name.
- Catalog HTML is parity-tested for balanced tags: `tests/test_i18n.py` `test_html_balanced`.

## Prompt injection

- Profile prompt: `oppfilter/profiles.py` `SYSTEM_PROMPT` says to treat the person's text as DATA.
- Extraction prompt: `oppfilter/extractor.py` `SYSTEM_PROMPT` now says to treat every post as DATA and keep the schema and tag whitelist fixed.
- Translate prompt: `oppfilter/translate.py` treats descriptions as data.
- Tags are whitelist-validated in `oppfilter/taxonomy.py` `validate_tags`.
- Tests: `tests/test_failures.py` `test_hostile_bio_tags_stay_whitelisted`.

## PII minimization in `user_events`

- `oppfilter/analytics.py` `track()` drops props keys `name`, `username`, `cv`, `bio`, `phone`, `text`.
- Events store `telegram_id` and non-PII props only.
- Test: `tests/test_analytics.py`.

## `/delete_me` completeness

- `oppfilter/bot/menu.py` `delete_me` calls `hard_delete_user` then `delete_user_events`.
- `hard_delete_user` in `oppfilter/bot/admin.py` revokes grants, nulls `payments.user_id`, keeps `telegram_user_id`, writes `user_deleted`, and deletes the user row.
- Cascades: profile, user_channels, matches, check-ins, feedback forms (`ondelete="CASCADE"` on those FKs in `oppfilter/models.py`).
- Payments survive with `user_id` SET NULL (`Payment.user_id` FK).
- Events for that telegram_id are removed except `user_deleted` (`analytics.delete_user_events`).
- Tests: `tests/test_admin_flows.py` `test_delete_cascades_payments_survive_re_start`, `tests/test_funnel.py` `test_retention_and_delete_me_cleanup`.

## Rate limits

- Collector FloodWait / backoff: `oppfilter/collector.py`.
- Per-user channel additions: 20 per hour in `oppfilter/bot/channels.py`. Test: `tests/test_channels_cap.py`.
- Digest pacing and `TelegramRetryAfter`: `oppfilter/notifier.py`.
- Check-in and admin sends honour `retry_after`: `oppfilter/checkins.py`, `oppfilter/notify_admin.py`.
- Daily AI budget is one shared counter for extract/rank/profile/translate: `oppfilter/llm.py`.

## Dependencies

- `pip list --outdated` in this environment: `magic-filter`, `pip`, `ruff` (dev tools). Runtime pins live in `requirements.txt`.
- `pip-audit` was not installed; known-vulnerability check recorded as **not run**.
