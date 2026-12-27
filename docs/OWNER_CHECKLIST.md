# Owner checklist

Do these steps in order after you merge. Copy-paste the commands. Never paste secret values into chat, git, or tickets.

## 1. Merge and let Railway redeploy

1. Merge the pull request into `main`.
2. In Railway, wait until both **bot** and **worker** finish deploying.
3. Confirm the start commands:
   - bot: `python -m oppfilter.bot`
   - worker: `python -m oppfilter.worker`
4. Confirm each service still has **1** replica.

The image default starts the bot. The worker must keep its own start command.

## 2. Confirm the migration ran

Set the worker pre-deploy command to:

```
python -m scripts.check_env --worker && alembic upgrade head && python -m scripts.seed
```

If you need to apply migrations yourself:

```
railway run alembic upgrade head
```

Then check the current revision:

```
railway run alembic current
```

You should see `a51analytics`. That revision creates schema `analytics` and the read-only views.

## 3. Confirm channels are seeded

The seed runs from the container and reads `channels_pack.txt` from the image. It is safe to run again.

```
railway run python -m scripts.seed
```

The output should mention channels added or already present, then `done`. A fresh database should end with 77 shared channels. If the first line says `channels_pack.txt not found`, the image was built without that file. Rebuild and redeploy.

## 4. Confirm the worker is the only Telegram client

Open the worker logs. You should see the session source (`string` or `file`) and the Telegram account id. You should not see a session string.

If a second worker is running, its log says `another worker is active, standing by`. Stop the extra process. Keep one worker replica.

## 5. Create the read-only role

Set `METABASE_RO_PASSWORD` on the service you use for one-off commands. Then:

```
railway run python -m scripts.create_readonly_role
```

Or:

```
railway ssh
python -m scripts.create_readonly_role
```

The script prints `readonly role ready`. It never prints the password.

## 6. Deploy Metabase

Follow `docs/ANALYTICS.md`:

1. Add a second small Postgres for Metabase itself.
2. Add a service from Docker image `metabase/metabase:latest`.
3. Set the `MB_DB_*` variables from that second database.
4. Generate a public domain.
5. Set a strong Metabase admin password.
6. Load the saved questions:

```
railway run python -m scripts.metabase_bootstrap
```

## 7. Optional Sentry

If you want error reports, set `SENTRY_DSN` on bot and worker, then redeploy both. Leave it blank to keep Sentry off.

## 8. Smoke-check the bot

1. Send `/start`. Ukrainian is first. Ignoring the picker continues in Ukrainian.
2. Open **Налаштування** and **Зворотний зв'язок**.
3. Send `/admin`. A non-admin gets nothing. You should see the Ukrainian panel.
4. Open **Стан системи**. Collection should not be paused.

## Rollback

1. In Railway, redeploy the previous successful bot and worker deployments.
2. If a migration must be undone, stop bot and worker first, then run `railway run alembic downgrade -1` only if you know the previous revision is safe.
3. Do not start a local worker with the production `TG_SESSION_STRING`.
4. If the monitoring session was killed, follow the pause steps in `docs/RUNBOOK.md` before starting the worker again.
