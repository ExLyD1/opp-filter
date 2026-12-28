# Analytics with Metabase

This guide is for a non-expert. You will add a second small Postgres for Metabase itself, run Metabase, then run two scripts. Never paste passwords into chat or git.

The product database stays as it is. Metabase reads only the `analytics` views. Those views hide usernames, profile text, CV text, feedback text, and Telegram ids.

## 1. Add a second Postgres for Metabase

1. Open the Railway project.
2. Click **New**.
3. Choose **Database** → **PostgreSQL**.
4. Name it something like `metabase-db`.
5. Open that new database → **Variables**. You will copy host, port, user, password, and database name into Metabase in the next step. Do not put these values in git.

The existing product Postgres stays attached to `bot` and `worker`.

## 2. Add Metabase

1. Click **New** → **Docker Image**.
2. Image: `metabase/metabase:latest`
3. Open the new service → **Variables** and add:

```
MB_DB_TYPE=postgres
MB_DB_DBNAME=<metabase database name>
MB_DB_PORT=5432
MB_DB_USER=<metabase database user>
MB_DB_PASS=<metabase database password>
MB_DB_HOST=<metabase database host>
```

Use the values from the **metabase-db** plugin, not from the product database.

4. Open **Settings** → **Networking** → **Generate Domain**. This is the public Metabase URL (`MB_URL`).
5. Wait until the service is running, then open the domain in a browser.

## 3. Set a strong admin password

On first open, Metabase asks you to create an admin user. Use a long unique password. Store it in a password manager. You will also put it in Railway variables for the bootstrap script:

```
MB_URL=https://<your-metabase-domain>
MB_ADMIN_EMAIL=<the admin email>
MB_ADMIN_PASSWORD=<the admin password>
```

Add those variables to a service that can run one-off commands (the `bot` service is fine). Also add:

```
METABASE_RO_PASSWORD=<a new long password for the read-only role>
PG_HOST=<product postgres host>
PG_PORT=5432
PG_DB=<product postgres database name>
```

`PG_*` values come from the **product** Postgres plugin.

## 4. Create the read-only role

From your computer, in the product repo:

```
railway run python -m scripts.create_readonly_role
```

Or in the Railway service shell:

```
railway ssh
python -m scripts.create_readonly_role
```

The script prints `readonly role ready`. It never prints the password. You can run it again later; it updates the same role.

## 5. Load the saved questions

```
railway run python -m scripts.metabase_bootstrap
```

This creates the Postgres connection with user `metabase_ro`, a collection named **Oppfilter**, one saved question per file in `analytics/queries/`, and a dashboard named **Overview**. Running it again does not duplicate those items.

## 6. Read the dashboard

Open Metabase → **Oppfilter** → **Overview**.

- `funnel_by_step` shows how many people reached each step.
- `dropoff_after_error` shows people whose last action was an error.
- `errors_by_code_week` shows which errors are common.
- `retention_by_signup_week` shows who came back.
- `days_since_last_active` shows silent users.
- `trial_to_paid` shows conversion.
- `cost_vs_revenue_per_user` compares AI spend and Stars.
- `blocked_bot_rate` shows blocks.
- `channel_health` shows channel status.
- `feedback_by_category` shows feedback counts only.

## How to find where users leave

1. Open the saved question `dropoff_after_error`.
2. Look at `error_code`. Examples: `profile_failed`, `cv_unreadable`, `paywall_shown`, `handler_error`, `bot_blocked`.
3. `ago` tells you how long ago that last error happened.
4. If many people share the same last error, that is the stuck point. For example, lots of `profile_failed` means profile reading is the problem; lots of `bot_blocked` means people left after blocking the bot.
5. Open `errors_by_code_week` to see whether that error is growing.

The questions never show the user's message text.
