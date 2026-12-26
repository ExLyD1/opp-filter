# Gate log

Append-only record of plans and test-gate results. Docker was unavailable; gates ran with Postgres 16 on localhost:5432 and database `oppfilter_test`. Always-on gate = `ruff check .`, `ruff format --check .`, `pytest -q`, and alembic up/down/up on `oppfilter_migrate` when a migration landed.

## M0.1 — Branch, secrets hygiene, baseline

Plan: create worktree branch `cursor/oppfilter-v1-0918`; extend `.gitignore`; create PROGRESS, DECISIONS, HUMAN_TODO, GATE_LOG; run the baseline.

Gate:
- `ruff check .` → All checks passed
- `ruff format --check .` → 48 files already formatted
- `pytest -q` → 60 passed
- secret path grep → empty

## M0.2 — Test fakes and clock

Plan: add `oppfilter/clock.py`, fakes, factories, `tests/test_fakes.py`.

Gate: ruff pass; `pytest -q` → 68 passed.

## M0.3 — Config consolidation

Plan: extend `oppfilter/config.py` and `.env.example`; add `tests/test_config.py`.

Gate: ruff pass; `pytest -q` → 70 passed.

## M1.1 — Session sources and fingerprint

Plan: load monitoring session from string or file; apply tdata fingerprint; refuse personal ids.

Gate: always-on pass; collector/session tests included.

## M1.2 — Read-only verification script

Plan: `scripts/verify_account.py` prints non-secret facts only.

Gate: `tests/test_verify_account.py` included in the suite.

## M1.3 — Collector reads public channels without joining

Plan: read public channels without JoinChannelRequest.

Gate: `tests/test_collector.py` included.

## M1.4 — Persistent connection

Plan: worker holds one Telethon client.

Gate: always-on pass.

## M1.5 — Personal-session quarantine

Plan: refuse personal ids; gitignore session files.

Gate: always-on pass.

## M1.6 — Pricing table and model-id safety

Plan: pin Anthropic prices; unknown models use expensive rates.

Gate: `tests/test_pricing.py` included; suite 92 passed after Phase 1.

## M2.1 — Schema migration A (access)

Plan: access columns, `access_grants`, data migration for legacy onboarded users.

Gate: alembic up/down/up on `oppfilter_migrate`; `tests/test_migrations.py`.

## M2.2 — Trial starts at onboarding completion

Plan: trial starts in `finish_setup`, 7 days, idempotent.

Gate: `pytest tests/test_access.py -q`.

## M2.3 — Free-access grants

Plan: `grant_free` / `claim_grant_on_start` / `revoke_free` edge cases.

Gate: `pytest tests/test_grants.py -q`.

## M2.4 — Entitlement everywhere

Plan: one `User.is_entitled` definition, including profile interest tags; digest ranks only entitled users.

Gate: `tests/test_entitlement.py` table-driven status×paused×dates plus mixed digest of 10 users.

## M2.5 — Billing: monthly only + Stars subscription mechanics

Plan: monthly Stars via `createInvoiceLink`; first/renewal/duplicate/trial/expiry/free cases.

Gate: `pytest tests/test_billing.py -q`.

## M2.6 — After-trial and paywall UX

Plan: one paywall per expiry; resubscribe resumes; profile and channels intact.

Gate: `tests/test_paywall.py`.

## M3.1 — Admin gate and navigation

Plan: `IsAdmin` on every admin entry; silent ignore for others.

Gate: `tests/test_admin.py`.

## M3.2 — Users list

Plan: pagination 10 per page; filters; boundaries 0/1/10/11/25.

Gate: `tests/test_admin.py` `test_users_page_db_pagination`.

## M3.3 — Grant / revoke flows

Plan: grant before the user exists; claim on `/start`; revoke fallback.

Gate: `tests/test_admin_flows.py` `test_grant_before_user_exists_end_to_end`.

## M3.4 — Delete user

Plan: cascade delete; payments survive; grants revoked; re-`/start` is a clean user.

Gate: `tests/test_admin_flows.py` `test_delete_cascades_payments_survive_re_start`.

## M3.5 — Stats screen

Plan: seeded stats queries.

Gate: `tests/test_admin.py` `test_stats_queries_seeded_counts`.

## M3.6 — System health + alerts

Plan: health screen and deduped alerts.

Gate: always-on pass.

## M4.1 — Data model

Plan: `checkins` table and one open check-in per user.

Gate: migration up/down/up.

## M4.2 — Scheduler job

Plan: hourly idempotent check-ins; day 7/10/13; No; blocked; paid flag; quiet hours; 09:00–21:00.

Gate: `pytest tests/test_checkins.py -q`.

## M4.3 — Auto-renew cancellation for paid users

Plan: `editUserStarSubscription`; success, failure, missing charge id.

Gate: `tests/test_cancel.py`.

## M4.4 — Admin notification plumbing

Plan: `notify_admins` with dedup.

Gate: `tests/test_notify_admin.py`.

## M5.1 — Events table and tracker

Plan: `user_events` and `track()` that never raises.

Gate: `tests/test_analytics.py`.

## M5.2 — Instrumentation

Plan: one event per user action for every canonical name.

Gate: `tests/test_instrumentation.py`.

## M5.3 — Funnel and cohort queries + admin screen

Plan: seeded funnel with exact counts and conversion %.

Gate: `pytest tests/test_funnel.py -q`.

## M5.4 — Retention of analytics data

Plan: purge events older than 400 days; `/delete_me` cleanup.

Gate: `tests/test_funnel.py` `test_retention_and_delete_me_cleanup`.

## M6.1 — i18n infrastructure

Plan: uk/en catalogs, `t()`, leftover-language heuristic, HTML balance.

Gate: `tests/test_i18n.py`.

## M6.2 — Language choice and switching

Plan: English onboarding emits zero Ukrainian UI; switch re-sends the keyboard.

Later change: new users default to Ukrainian regardless of Telegram `language_code`. The picker still appears, Ukrainian first. Ignoring it continues in Ukrainian. After English is chosen, the English-only UI rule still holds.

Gate: `tests/test_i18n_flow.py`.

## M6.3 — Localized opportunity content

Plan: translate once, cache, fail open, Ukrainian users never translate.

Gate: `tests/test_translate.py`.

## M7.1 — Card buttons

Plan: three buttons, repeat press, foreign user rejected, legacy 1/-1.

Gate: `tests/test_feedback.py`.

## M7.2 — Periodic rating form

Plan: schedule, rating, comment, skip, no duplicate, entitled-only, no check-in clash.

Gate: `tests/test_feedback.py`.

## M7.3 — Admin visibility

Plan: stats show feedback counts and comments.

Gate: always-on pass.

## M8.1 — Evaluation harness

Plan: metric functions and `--dry-run` against fakes. Real spend is H3.

Gate: `pytest tests/test_eval_metrics.py -q`; `python -m scripts.eval_models --dry-run`.

## M8.2 — Cost model script

Plan: deterministic pricing formula tests.

Gate: always-on pass.

## M8.3 — Apply the decision

Plan: keep Haiku and the old price until H3. Mark `[H]`.

Gate: always-on pass; HUMAN_TODO H3 remains open.

## M8.4 — Spend visibility

Plan: `make spend` prints cost per entitled user for 7/30 days; shared budget; admin notify once per day.

Gate: `tests/test_spend.py`.

## M9.1 — Remove the per-user channel cap

Plan: 100 channels allowed; 21st add in an hour is rate-limited; soft admin alert once.

Gate: `tests/test_channels_cap.py`.

## M9.2 — Digest schedule defaults

Plan: new users `[8,20]`; migration rewrites only the old default; DST walk for Kyiv and Vienna.

Gate: `tests/test_digest_defaults.py`, `tests/test_dst.py`.

## M9.3 — Pipeline timing and freshness

Plan: pending batch is not lost and is never delivered twice.

Gate: always-on pass.

## M9.4 — Persistent FSM

Plan: Postgres FSM storage.

Gate: `tests/test_fsm.py`.

## M9.5 — Failure handling sweep

Plan: blocked digest, 429, invalid JSON, Anthropic down, DB drop, huge post, bad CV, hostile bio.

Gate: `tests/test_failures.py`.

## M9.6 — Seed and pack tooling for the new account

Plan: text-file channel loader.

Gate: `tests/test_seed_loader.py`.

## M10.1 — Services layout

Plan: Railway bot/worker/postgres layout; import side-effect test.

Gate: `tests/test_import_side_effects.py`.

## M10.2 — Environment variables

Plan: RUNBOOK table and `scripts/check_env.py`.

Gate: `tests/test_check_env.py`; `python -m scripts.check_env --example .env.example`.

## M10.3 — Observability and operations

Plan: structured logs, redaction, heartbeat, backup target.

Gate: `tests/test_logging_redact.py`.

## M10.4 — RUNBOOK

Plan: copy-paste deploy, restore, price change, env table.

Gate: `tests/test_docs_lint.py`.

## M11.1 — End-to-end simulation

Plan: 21-day simulation with fakes and real product code; 44 users; every M11.1 invariant; under 90 seconds.

Gate: `tests/test_e2e_simulation.py` and `python -m scripts.simulate`.

## M11.2 — Security review

Plan: write `docs/SECURITY_REVIEW.md` against the M11.2 checklist with file evidence.

Gate: review document present; hostile-bio and delete tests in the suite.

## M11.3 — Documentation

Plan: README, ADMIN_GUIDE, ARCHITECTURE match the shipped product.

Gate: docs present; RUNBOOK lint still passes.

## Rejection-fix re-gate

The coordinator rejected the previous completion because several milestones were marked `[x]` while acceptance tests were thin or missing. This pass added the named tests, rebuilt the simulation, and re-ran the FINAL GATE.

FINAL GATE (2026-12-21 19:04 Europe/Vienna):
- `ruff check .` → All checks passed
- `ruff format --check .` → 120 files already formatted
- `pytest -q` → 208 passed in 73.91s
- `alembic upgrade head && alembic downgrade base && alembic upgrade head` on `oppfilter_migrate` → OK
- `python -m scripts.check_env --example .env.example` → PASS
- `python -c "import oppfilter.bot.__main__, oppfilter.worker"` → OK
- `git ls-files | grep -Ei "\.env$|tdata|\.session|sessions/"` → empty
- `python -m scripts.simulate` → 44 users, 21 days, 0 violations, 48.15s; tiny-budget variant 0 violations

Simulation summary:
```
users                    44
days                     21
posts                    525
extract_items            525
rank_calls               1187
rank_bound               1236
spend                    0.393
paused_no                6
paused_silent            5
funnel_start             44
funnel_onboarded         42
elapsed_s                48.15
violations               []
outcomes                 {'kept': 32, 'paused_no': 6, 'paused_silent': 5}
```

M8.3 remains [H] until H3.
