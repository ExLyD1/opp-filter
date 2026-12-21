# Gate log

Append-only record of plans and test-gate results.

## M0.1 — Branch, secrets hygiene, baseline

Plan:
- Create branch `cursor/oppfilter-v1-0918` in worktree `/tmp/oppfilter-v1`.
- Extend `.gitignore` with `tdata/`, `.grok/`, `.env.monitor`, `.session-string`.
- Create PROGRESS, DECISIONS, HUMAN_TODO, GATE_LOG.
- Run baseline lint/format/test and record results.

Baseline (2026-12-21, Docker unavailable, Postgres 16 on localhost:5432, db `oppfilter_test`):
- `ruff check .` → All checks passed
- `ruff format --check .` → 48 files already formatted
- `pytest -q` → 60 passed in 4.12s
- `git ls-files | grep -Ei "\.env$|tdata|\.session|sessions/"` → empty
- `git check-ignore -v` confirms `.env`, `tdata/`, `sessions/`, `*.session`, `*.session-journal`, `run.log`, `.grok/`, `.env.monitor`, `.session-string`
- History scan: no secret files were ever tracked. `api_hash` appears only as a field/variable name in source, never as a committed secret file. Owner still re-checks on the machine that holds the real files (H8).

## M0.3 — Config consolidation

Plan: extend `oppfilter/config.py` with every setting the spec introduces; update `.env.example`; add `tests/test_config.py`. Keep `PRICE_STARS_QUARTERLY` parsed. Normalize Railway DATABASE_URL schemes.

Gate:
- `ruff check .` → pass
- `ruff format --check .` → pass
- `pytest -q` → 70 passed

## Phase 1 gates

M1.1–M1.6: `ruff check .` pass; `ruff format --check .` pass; `pytest -q` → 92 passed.
Alembic on scratch DB `oppfilter_migrate`: upgrade head, downgrade -1, upgrade head → OK.
`pytest tests/test_collector.py -q` included in the full suite.

## Phase 1 review

Findings checked: session tools print no secret substrings; collector never issues JoinChannelRequest for public channels; worker holds one client; personal-id guard raises; unknown model ids use expensive rates. No valid blocking findings.

## M0.2 — Test fakes and clock

Plan: add `oppfilter/clock.py`, `tests/fakes/{telegram,telethon,llm}.py`, `tests/factories.py`, and `tests/test_fakes.py`. Wire factories/fakes into `tests/test_wiring.py`.

Gate:
- `ruff check .` → pass
- `ruff format --check .` → pass
- `pytest -q` → 68 passed

## Phase 2 gates

M2.1–M2.6: targeted access/grants/billing/entitlement tests passed; ruff clean. Commits `6affc3e` … `39153ea`.

## Phases 3–11 gates

Plan: finish admin, check-ins, analytics, i18n, feedback, eval harness, robustness, Railway files, simulation, and docs in `/tmp/oppfilter-v1`.

Always-on / FINAL GATE (2026-12-21):
- `ruff check .` → All checks passed
- `ruff format --check .` → 109 files already formatted
- `pytest -q` → 151 passed
- `alembic upgrade head && alembic downgrade base && alembic upgrade head` on `oppfilter_migrate` → OK
- `python -m scripts.check_env --example .env.example` → PASS
- `python -c "import oppfilter.bot.__main__, oppfilter.worker"` → OK
- `git ls-files | grep -Ei "\.env$|tdata|\.session|sessions/"` → empty
- `python -m scripts.eval_models --dry-run` → wrote docs/EVAL_REPORT.md, spend $0
- `python -m scripts.simulate` → 40 users, 21 days, 0 violations

## Phase reviews

Phase 3: IsAdmin re-checks every callback; non-admins ignored; delete/revoke confirm.
Phase 4: paused users are not entitled; check-in job is idempotent; paid users keep paid time.
Phase 6: uk/en key sets match; English catalog has no stray Cyrillic except whitelist.
Phase 9: channel cap removed; DST walk test; FSM in Postgres.
Phase 10: one replica documented; secrets excluded from image.
M8.3 remains [H] until H3.
