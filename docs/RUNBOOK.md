# Runbook

Production path from GitHub to a running bot. Copy-paste the commands. Never paste secret values into chat, git, or tickets.

## BotFather

1. Open `@BotFather`.
2. `/newbot` or confirm the existing bot. Copy the token into a password manager, then into Railway secrets. Never commit it.
3. Stars subscriptions need **no** payment-provider token. Leave provider empty; invoices use currency `XTR`.
4. `/setcommands` twice, once per language:
   - Ukrainian: `start` — Почати; `menu` — Меню; `admin` — Адмін; `paysupport` — Оплата; `delete_me` — Видалити дані
   - English: `start` — Start; `menu` — Menu; `admin` — Admin; `paysupport` — Payment help; `delete_me` — Delete my data
5. `/setdescription` and `/setabouttext` in both languages: the bot filters youth opportunities from Telegram channels and sends a short digest.
6. If the token was ever pasted anywhere, revoke it in BotFather and rotate.

## Environment variables

| Name | Required? | Example shape | Service | Where to get it |
|---|---|---|---|---|
| `DATABASE_URL` | yes | `postgresql+asyncpg://USER:PASS@HOST:5432/DB` | bot, worker | Railway Postgres plugin. `postgres://` and `postgresql://` are rewritten automatically. |
| `BOT_TOKEN` | yes | `123456789:AA...` | bot, worker | BotFather |
| `ANTHROPIC_API_KEY` | yes | `sk-ant-...` | bot, worker | https://console.anthropic.com/settings/keys |
| `ADMIN_IDS` | yes | `111111,222222` | bot, worker | Your numeric Telegram user ids |
| `MODEL` | yes | `claude-haiku-4-5` | bot, worker | Default until H3; see `.env.example` |
| `EXTRACT_MODEL` | no | `claude-haiku-4-5` | worker | Leave blank to use `MODEL` |
| `RANK_MODEL` | no | `claude-haiku-4-5` | worker | Leave blank to use `MODEL` |
| `PROFILE_MODEL` | no | `claude-haiku-4-5` | bot | Leave blank to use `MODEL` |
| `TG_API_ID` | worker | `2040` | worker | Monitoring-account tdata package, not a personal my.telegram.org app |
| `TG_API_HASH` | worker | 32 hex chars | worker | Same tdata package. Never print it. |
| `TG_SESSION_STRING` | worker (preferred) | long session string | worker | `python -m scripts.session_tools import-package ./tdata` writes `.env.monitor` (gitignored) |
| `TG_DEVICE_MODEL` | worker | device string | worker | tdata fingerprint |
| `TG_SYSTEM_VERSION` | worker | OS string | worker | tdata fingerprint |
| `TG_APP_VERSION` | worker | app string | worker | tdata fingerprint |
| `TG_LANG_CODE` | worker | `en` | worker | tdata fingerprint |
| `TG_SYSTEM_LANG_CODE` | worker | `en-US` | worker | tdata fingerprint |
| `PERSONAL_TG_IDS` | worker | `333333` | worker | Your personal Telegram id; monitoring must refuse it |
| `TRIAL_DAYS` | no | `7` | bot, worker | Product default |
| `PRICE_STARS_MONTHLY` | no | `199` | bot | Set after H3 / `python -m scripts.pricing_calc` |
| `DAILY_USD_BUDGET` | no | `5.0` | worker, bot | Hard daily AI cap covering extract, rank, profile, translate |
| `CHECKIN_INTERVAL_DAYS` | no | `7` | worker | Check-in cadence |
| `CHECKIN_REMINDER_AFTER_DAYS` | no | `3` | worker | Round-2 delay |
| `CHECKIN_GRACE_DAYS` | no | `3` | worker | Pause after silence |
| `CHECKIN_PAID_BEHAVIOR` | no | `keep_until_period_end` | worker | ASSUMPTION: paid users keep paid time |
| `FEEDBACK_FORM_INTERVAL_DAYS` | no | `14` | worker | Rating form cadence |
| `DEFAULT_DIGEST_HOURS` | no | `8,20` | bot | New-user slots |
| `LOG_LEVEL` | no | `INFO` | bot, worker | Logging |
| `TZ` | yes in production | `UTC` | bot, worker | Keep process timezone UTC; user slots use each user's `tz` |
| `USE_BATCH_API` | no | `true` | worker | Batch extraction |
| `EXTRACT_SYNC_FRESH_MINUTES` | no | `0` | worker | `>0` extracts fresh posts synchronously |
| `SENTRY_DSN` | no | blank | bot, worker | Optional. Leave blank to disable. Never commit a real DSN. |
| `METABASE_RO_PASSWORD` | only for analytics setup | blank | one-off scripts | Password for role `metabase_ro`. See `docs/ANALYTICS.md`. |

Validate without printing values:

```
python -m scripts.check_env --example .env.example
python -m scripts.check_env
python -m scripts.check_env --worker
```

The bot check does not require `TG_API_ID` or `TG_API_HASH`. The worker check requires those two and either `TG_SESSION_STRING` or an existing session file. If `SESSION_PATH` looks like `/app/...` and the check is not running in a container, it prints a warning and still succeeds.

## Railway project

1. Create a Railway project from this GitHub repo.
2. Add the Postgres plugin. Confirm `DATABASE_URL` is injected into bot and worker.
3. Create service `bot`:
   - Start: `python -m oppfilter.bot`
   - Replicas: **1**
   - Pre-deploy: `python -m scripts.check_env && alembic upgrade head`
4. Create service `worker`:
   - Start: `python -m oppfilter.worker`
   - Replicas: **1**
   - Pre-deploy: `python -m scripts.check_env --worker && alembic upgrade head && python -m scripts.seed`

The Docker image default command is the bot (`python -m oppfilter.bot`). Always set the worker start command explicitly. Never leave the worker on the image default.

5. Prefer `TG_SESSION_STRING` as a Railway secret. If a file is required, mount a volume at `/app/sessions`.
6. Restart policy: restart on failure.
7. Set `TZ=UTC` on both services.

## First deploy order

postgres → migrations → seed channels → worker → bot.

Verify the monitoring account (H1) **before** the first worker start.

```
# After Postgres is up and variables are set:
railway run python -m scripts.check_env --worker
railway run alembic upgrade head
railway run python -m scripts.seed
# then start worker, then bot
```

The image copies `channels_pack.txt` (77 handles, one per line, `#` comments allowed). `python -m scripts.seed` reads that file, stays idempotent, and prints counts only. It does not need `prototype/`.

One-off commands: `railway run <cmd>` or the service shell in the dashboard.

## Smoke test

- `/start` asks for language, Ukrainian first and default, then profile. Ignoring the picker continues in Ukrainian.
- New users get `lang=uk` regardless of Telegram `language_code`.
- Trial starts only after onboarding completes, and lasts `TRIAL_DAYS`.
- Main menu: Профіль, Канали, Що я пропустив, Сповіщення, Підписка, Налаштування, Зворотний зв'язок. `/help` still works. Old labels `⚙️ Сповіщення` and `❓ Допомога` are accepted for one release.
- Admin `/admin` is silent for non-admins. The panel is Ukrainian.
- Worker logs show collect/extract without a second Telegram client.
- Worker logs name the session source (`string` or `file`) and the Telegram account id. They never print the session string.
- If a second worker starts, it logs `another worker is active, standing by` and waits. It does not touch Telegram.
- Admin **Стан системи** shows whether collection is paused and why.
- A free grant via `/admin` → Видати доступ makes the friend entitled after `/start`.
- Paywall appears once after trial expiry.
- Feedback does not require a subscription. Apply the `feedback_messages` migration with `alembic upgrade head`.
- After `alembic upgrade head`, schema `analytics` exists with read-only views. See `docs/ANALYTICS.md`.

## Rotate secrets

- BotFather token: revoke in BotFather, paste the new token into Railway, redeploy bot and worker.
- Anthropic key: rotate in the Anthropic console, update Railway, redeploy both services.
- Monitoring session: stop the worker, replace `TG_SESSION_STRING`, start **one** worker only.

## If the monitoring account is banned

1. Stop the worker and wait until it exits.
2. Import a new account package: `python -m scripts.session_tools import-package ./tdata`
3. Update fingerprint env vars and `TG_SESSION_STRING`.
4. Keep `channels.account_id` for a future second account.
5. Start one worker. Re-seed if needed: `railway run python -m scripts.seed`

## Costs

- `make spend` prints per-stage spend and cost per entitled user for the last 7 and 30 days.
- Daily cap: `DAILY_USD_BUDGET`. One shared counter covers extract, rank, profile, and translate. Admins are notified once per day when it trips.
- Price: `PRICE_STARS_MONTHLY`. The paywall reads this setting.

## How to change the price

1. Run `python -m scripts.pricing_calc` after H3, or pick a Stars amount.
2. Set `PRICE_STARS_MONTHLY` in Railway for bot and worker.
3. Redeploy the bot. New invoices use the new amount. Existing paid periods keep their `subscription_until`.
4. Confirm the paywall and billing screen show the new number.

## Backup and restore

Backup:

```
make backup-db
```

On Railway:

```
railway run pg_dump --format=custom --file=oppfilter.dump
```

Restore onto an empty database:

```
# stop bot and worker first
railway run pg_restore --clean --if-exists --dbname "$DATABASE_URL" oppfilter.dump
# or for a plain SQL dump:
railway run psql "$DATABASE_URL" < backup.sql
railway run alembic upgrade head
# start worker, then bot
```

Never restore over a live worker that still holds the monitoring session.

## Stop the worker safely

Stop the Railway worker service and wait until it exits before starting another process with the same session.

The worker takes a Postgres lock at startup. A second worker stands by and retries every 60 seconds. It never exits just because the lock is busy, so Railway will not restart-loop it.

## If collection is paused after a session error

If Telegram reports that the session was used from two places, revoked, or the account is gone, the worker stops collection, disconnects, and messages every admin in Ukrainian with the fix steps. The same notice is sent at most once per 24 hours while paused.

1. Stop the worker and wait until it exits.
2. Log in again: `python -m scripts.login`
3. Make a session string: `python -m scripts.session_tools to-string`
4. Replace `TG_SESSION_STRING` on the **worker** service only.
5. Redeploy the worker once.

Do not start a local worker while production holds the same session.

## Analytics retention

Events older than 400 days are deleted by the daily worker job. `/delete_me` removes the user's events except an anonymous `user_deleted` row.

## Channel ceiling

Reading without joining avoids Telegram's ~500 membership ceiling. Users may add many channels; additions are rate-limited to 20 per user per hour. `channels.account_id` stays for a future second account.

## Never do

- Two replicas of bot or worker.
- Run the worker locally while production holds the same session.
- Post `.env`, `tdata/`, or session files anywhere.
- Use a personal Telegram session for monitoring.
- Leave the worker start command as the image default. The default starts the bot.

## Analytics and Metabase

See `docs/ANALYTICS.md`. After merge, run `alembic upgrade head` so schema `analytics` exists, then create role `metabase_ro` with `python -m scripts.create_readonly_role`.

## Personal sessions (H2)

Move `session.session`, `sessions/monitor.PERSONAL_BACKUP.session`, and any old personal `sessions/monitor.session` to `~/secure-backup/`. Put the personal Telegram id in `PERSONAL_TG_IDS`.
