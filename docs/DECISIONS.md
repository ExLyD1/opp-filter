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

## 2026-12-21 — Telegram Bot API subscription_period

Official docs at https://core.telegram.org/bots/api (Bot API 10.5, fetched 2026-12-21): `subscription_period` is documented on `createInvoiceLink`, not on `sendInvoice`. `editUserStarSubscription` exists. Recurring monthly invoices therefore use `createInvoiceLink` plus an inline URL button. See M2.5.
