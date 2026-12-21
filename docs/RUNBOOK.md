# Runbook

Production path from GitHub to a running bot. The owner clicks the buttons; this repo prepares the files.

## BotFather

1. Open @BotFather, `/newbot` or confirm the existing bot.
2. Stars need no payment-provider token.
3. `/setcommands` in Ukrainian and English: `start`, `menu`, `admin`, `paysupport`, `delete_me`.
4. Set description and about in both languages.
5. Copy the token into Railway secrets. Never commit it.

## Railway

1. Create a project. Add the Postgres plugin. `DATABASE_URL` is injected; `config.py` rewrites `postgres://` and `postgresql://` to `postgresql+asyncpg://`.
2. Create service `bot`: start `python -m oppfilter.bot`, **exactly one replica**.
3. Create service `worker`: start `python -m oppfilter.worker`, **exactly one replica**. Two MTProto clients on one auth key get the account banned.
4. Pre-deploy for both: `python -m scripts.check_env` then `alembic upgrade head`. Worker-only env check: `python -m scripts.check_env --worker`.
5. Prefer `TG_SESSION_STRING` as a Railway secret. If a file is required, mount a volume at `/app/sessions`.
6. Restart policy: restart on failure.

## First deploy order

postgres → migrations → seed channels → worker → bot.

Verify the monitoring account (H1) **before** the first worker start.

One-off seed:

```
railway run python -m scripts.seed
```

Handles can live in `channels_pack.txt` (one per line, `#` comments).

## Smoke test

- `/start` asks for language, then profile.
- Trial starts only after onboarding completes.
- Admin `/admin` is silent for non-admins.
- Worker logs show collect/extract without a second Telegram client.

## Rotate secrets

- BotFather token: revoke in BotFather, paste the new token into Railway, redeploy bot.
- Anthropic key: rotate in the Anthropic console, update Railway, redeploy both services.
- Monitoring session: stop the worker, replace `TG_SESSION_STRING`, start one worker only.

## If the monitoring account is banned

1. Stop the worker.
2. Import a new account package with `python -m scripts.session_tools import-package`.
3. Update fingerprint env vars.
4. Keep `channels.account_id` for a future second account.
5. Start one worker.

## Costs

- `make spend` shows AI spend.
- Daily cap: `DAILY_USD_BUDGET`.
- Price: `PRICE_STARS_MONTHLY`.

## Stop the worker safely

Stop the Railway worker service and wait until it exits before starting another process with the same session.

## Never do

- Two replicas of bot or worker.
- Run the worker locally while production holds the same session.
- Post `.env`, `tdata/`, or session files anywhere.

## Personal sessions (H2)

Move `session.session`, `sessions/monitor.PERSONAL_BACKUP.session`, and any old personal `sessions/monitor.session` to `~/secure-backup/`. Put the personal Telegram id in `PERSONAL_TG_IDS`.

## Analytics retention

Events older than 400 days are deleted by the daily worker job.

## Channel ceiling

Reading without joining avoids Telegram's ~500 membership ceiling. `channels.account_id` stays for a future second account.

## Backup

```
make backup-db
```

Restore with `pg_restore` or `psql` from the dump. Document the Railway CLI `pg_dump` invocation in the deploy notes.
