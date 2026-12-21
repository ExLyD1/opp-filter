# Human TODO

Things only the owner can do. These never block the build loop.

## H1 — Verify the new monitoring account

Status: open. Do not run this from two machines at once.

1. On the machine that holds `tdata/`, run:
   ```
   python -m scripts.session_tools import-package ./tdata
   ```
   Expected: prints only non-secret facts (file written, api_id, device_model, app_version, dc) and the names of env vars to set. Writes `./.env.monitor` (gitignored, chmod 600). Never prints api_hash, phone, or auth_key.
2. Copy `TG_API_ID`, `TG_API_HASH`, and the fingerprint fields from `./.env.monitor` into `.env` (or Railway secrets). Do not commit `.env.monitor`.
3. Set `PERSONAL_TG_IDS` to your personal Telegram user id (comma-separated if more than one).
4. Run:
   ```
   python -m scripts.verify_account
   ```
   Expected: `authorized: yes`, not the personal id, last 2 digits of the phone only, and a table of pack channels all `OK`.
5. If the session is rejected, run the opentele fallback:
   ```
   pip install -r requirements-tools.txt
   python -m scripts.session_tools convert-tdata ./tdata
   ```
   then repeat step 4.

## H2 — Move personal sessions out of the repo

Status: open. The build environment does not contain these files, so the owner must do the move.

Move these paths, if they exist, to `~/secure-backup/` (outside the repository):

- `session.session` (repo root)
- `sessions/monitor.PERSONAL_BACKUP.session`
- the old `sessions/monitor.session` if it belongs to the personal account

Then put the personal Telegram user id into `PERSONAL_TG_IDS`. See `docs/RUNBOOK.md` for the exact commands. Do not print session contents.

## H3 — Run the model evaluation

Status: open. Spends real Anthropic money, hard cap $3.

```
python -m scripts.eval_models --max-usd 3
```

Needs `ANTHROPIC_API_KEY`. Read `docs/EVAL_REPORT.md`, spot-check the 25 disagreements, then:

```
python -m scripts.pricing_calc
```

Choose the price. Edit `.env.example` and `PRICE_STARS_MONTHLY`, or tell the implementer the chosen numbers. Until this is done, the product keeps `claude-haiku-4-5` and `PRICE_STARS_MONTHLY=199`.

## H4 — BotFather

Status: open.

1. Create or confirm the production bot in @BotFather.
2. Set name, description, about, and commands in Ukrainian and English (see RUNBOOK).
3. Copy the token into Railway secrets. Never commit it. Rotate the token if it was ever pasted anywhere.
4. Stars need no payment-provider token.

## H5 — Railway

Status: open. The build does not create cloud resources.

1. Create the Railway project, add Postgres, create `bot` and `worker` services with **exactly one replica each**.
2. Paste variables from the RUNBOOK table.
3. Deploy in the order: postgres → migrations → seed channels → worker → bot.
4. Run `seed` as a one-off.
5. Verify the monitoring account (H1) **before** the first worker start.

## H6 — Real payment test

Status: open.

With a second Telegram account, buy the monthly plan in the live bot (a small real Stars purchase). Confirm `subscription_until`, the admin notification, and cancellation of auto-renew. Refund through Telegram if needed. `/paysupport` must contain a working contact.

## H7 — Add the first free users

Status: open.

In the admin panel, use `➕ Grant free` for each friend. Confirm each one gets free access when they open the bot.

## H8 — Confirm git history does not contain secrets

Status: open for the owner to re-check on the machine that has full history.

```
git log -p -S "api_hash" --all
git ls-files | grep -Ei "\.env$|tdata|\.session|sessions/"
```

The second command must print nothing. If history contains secrets, rotate those secrets (BotFather token, Anthropic key, monitoring session).

Build-time scan on 2026-12-21: no `.env` / `tdata/` / `*.session` / `sessions/` path was ever tracked. `api_hash` appears in history only as a source-code field name. Re-run the commands above on the machine that holds the real files.
