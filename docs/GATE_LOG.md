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

## M0.2 — Test fakes and clock

Plan: add `oppfilter/clock.py`, `tests/fakes/{telegram,telethon,llm}.py`, `tests/factories.py`, and `tests/test_fakes.py`. Wire factories/fakes into `tests/test_wiring.py`.

Gate:
- `ruff check .` → pass
- `ruff format --check .` → pass
- `pytest -q` → 68 passed
