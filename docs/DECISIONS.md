# Decisions

Every ambiguity resolved during the v1 build. One paragraph each: date, question, choice, reason.

## 2026-12-21 — Branch name, push, and pull request

The spec (section 3.6.6) asks for branch `feat/v1` and "no pushing to a remote". This cloud environment requires branch `cursor/oppfilter-v1-0918`, commits, a push, and a pull request created by the coordinator. We work on `cursor/oppfilter-v1-0918`, commit per milestone, and push that branch. We still do not force-push, do not deploy, and do not create cloud resources.

## 2026-12-21 — Worktree isolation

The coordinator shares `/workspace`. All implementation, commits, and tests run in the git worktree `/tmp/oppfilter-v1` on branch `cursor/oppfilter-v1-0918`. `/workspace` is left untouched.

## 2026-12-21 — Docker unavailable in this sandbox

Docker is not available. Postgres 16 was started with the system package on port 5432. Tests use scratch database `oppfilter_test`. `ruff` and `pytest` run from a local venv. `make lint` / `make test` still exist for Docker-based development.

## 2026-12-21 — Secret files absent from this checkout

`.env`, `tdata/`, `sessions/`, and `session.session` are not present in this environment. Hygiene still gitignores them. Human gates H1/H2/H8 remain for the owner, who holds the real files.

## 2026-12-21 — Anthropic pricing source (for M1.6)

Source: https://docs.anthropic.com/en/docs/about-claude/pricing and https://docs.anthropic.com/en/docs/about-claude/models, fetched 2026-12-21. Numbers used in `oppfilter/pricing.py` are recorded there with the same date.

## 2026-12-21 — Trial tests updated

Existing tests assumed a 3-day trial starting at /start. The spec changes this to 7 days starting at onboarding completion. Tests that constructed entitled users now set `onboarded_at`. Trial length assertions follow `TRIAL_DAYS=7`.

## 2026-12-21 — Deleted users may start a new trial

A hard-deleted user who /starts again is a new user and gets a new trial. The admin confirm text says to pause instead if the owner wants to block them.

## 2026-12-21 — Combined remaining schema migration

The spec asked for per-milestone migrations B–E. Remaining columns and tables after access (checkins, user_events, feedback_forms, fsm_state, worker_heartbeat, matches.applied_at, post_analyses.description_en, digest default rewrite) landed in one revision `a99rest` so the scratch DB could move forward. Upgrade/downgrade/upgrade on `oppfilter_migrate` passed.

## 2026-12-21 — Check-in skip after recent card feedback

A user who pressed a digest-card feedback button in the last 3 days skips the next check-in round. Recorded as the spec SHOULD.

## 2026-12-21 — Paid check-in behaviour

ASSUMPTION flag `CHECKIN_PAID_BEHAVIOR=keep_until_period_end`: a paid user who says No or goes silent keeps delivery until `subscription_until`; auto-renew is cancelled with `editUserStarSubscription`.

## 2026-12-21 — Simulation population is 44 users

M11.1 says "40 users" and then lists groups that sum to 44: 8 trial-then-pay, 6 trial-then-silent, 10 free grants, 6 check-in No, 5 never answer, 3 block the bot, 2 abandon onboarding, plus 4 English-language users. The simulation keeps every listed group, so the population is 44. `tests/test_e2e_simulation.py` asserts `summary["users"] == 44`. Check-in No / silent / blocked users are free grants, because trial users are not checked in. The 10 free users and the paid users answer Yes so their outcomes stay distinct from the silent group.

## 2026-12-21 — Telegram Bot API subscription_period

Official docs at https://core.telegram.org/bots/api (Bot API 10.5, fetched 2026-12-21): `subscription_period` is documented on `createInvoiceLink`, not on `sendInvoice`. `editUserStarSubscription` exists. Recurring monthly invoices therefore use `createInvoiceLink` plus an inline URL button. See M2.5.
