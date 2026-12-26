# opp-filter

An AI filter over Telegram channels that post youth opportunities — scholarships,
internships, hackathons, grants, exchanges. Users describe themselves once; the bot
reads the channels for them and sends a short daily digest of only what actually
fits, with a hard age-eligibility guarantee.

There are **two things in this repository**:

| | What | Status |
|---|---|---|
| **`oppfilter/`** | The multi-user product: bot, pipeline, billing, Postgres | In development |
| Root `*.py` | The original single-user cron script | Still works, untouched |

The prototype is left exactly as it was so it keeps running daily. See
[the prototype section](#the-original-prototype) at the bottom.

---

## How the product works

```
collector (MTProto, dedicated account)   every 30 min
    └─ new posts ──────────────────────────► posts

extractor (Claude Haiku, Batch API)      ONCE PER POST, shared by all users
    └─ is_opportunity, tags, ages, dates, summary ──► post_analyses

matcher (pure SQL)                        FREE — no AI at all
    └─ age ∧ tags ∧ deadline ∧ format ──► ~8 candidates per user

ranker (Claude Haiku)                     ONE CALL PER USER PER DAY
    └─ profile nuance ──────────────────► ~3-5 keepers + "why you"

notifier (Bot API)                        rate-limited, one card per opportunity
```

### The one idea that makes it affordable

`PostAnalysis` is **1:1 with `Post`, not with `(Post, User)`**.

The prototype put the user's profile in every prompt, so cost grew as
`posts × users`. At 15k posts/month and 100 users that is 1.5M judgements —
more than any price this audience will pay. Here the expensive read happens
once per post for everybody, and per-user work is either free SQL or one small
call over already-extracted summaries.

Real traffic from the prototype's log ([run.log](run.log), 404 posts) is what
the design is fitted to:

| Verdict | Share | Where it is handled now |
|---|---|---|
| `not_eligible` | 39% | Free SQL in the matcher |
| `not_opportunity` | 21% | Terse LLM reject (~15 output tokens) |
| `expired` | 20% | Terse reject + a daily SQL deadline check |
| `eligible` / `unclear` | 20% | Extraction + ranker |

**Measured cost** (`make cost`): **$0.96 per 1,000 posts**, or **$0.48** on the
Batch API. At ~15k posts/month that is roughly **$7–15/month total**, regardless
of user count, plus ~$0.04–0.08 per active user per month for ranking.

### The tag taxonomy is load-bearing

Matching is free only because posts and profiles speak the **same fixed
vocabulary** ([taxonomy.py](oppfilter/taxonomy.py), 32 slugs). The extraction
prompt and the profile prompt receive the identical tag block, and any tag the
model invents is dropped rather than stored. Changing the list means re-tagging
history — it is a migration, not a config tweak.

---

## Access, language, and admin

- Trial is 7 days and starts when onboarding completes, not at `/start`. A user is entitled only after onboarding, with a profile that has interest tags, and only while not paused.
- Free access is granted only by the admin (`/admin` → Grant free, or `/grant @name`). Free users never see a paywall.
- After the trial, a monthly Telegram Stars subscription is required. Profile and channels stay if it lapses. The paywall is sent once per expiry.
- New users start in Ukrainian. `/start` still shows the language picker, with Ukrainian first and marked as the default. Ignoring the picker continues in Ukrainian. Users can switch in Налаштування. Switching re-sends the keyboard in the new language.
- The main menu is Профіль, Канали, Що я пропустив, Сповіщення, Підписка, Налаштування, and Зворотний зв'язок. `/help` still works.
- Weekly check-ins pause idle free users. Paid users keep the period they already paid for (`CHECKIN_PAID_BEHAVIOR=keep_until_period_end`).
- Cost controls: extraction is once per post; ranking runs only for entitled users with a shortlist; `DAILY_USD_BUDGET` caps extract, rank, profile, and translate together; `make spend` prints cost per entitled user for 7 and 30 days.
- Useful commands: `make test`, `make lint`, `make spend`, `python -m scripts.check_env --example .env.example`, `python -m scripts.simulate`.
- See [docs/ADMIN_GUIDE.md](docs/ADMIN_GUIDE.md), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md), and [docs/RUNBOOK.md](docs/RUNBOOK.md).

## Setup

Requires Docker. Everything runs in containers, including Postgres, so the host
needs nothing else.

```bash
cp .env.example .env      # then fill it in — see the notes in the file
make build
make up
make migrate
make seed                 # taxonomy + the shared channel pack
make login                # one-time interactive MTProto login (see warning below)
```

`make help` lists everything else.

### ⚠️ Use a dedicated Telegram account for monitoring

`make login` logs in the account that reads channels. **Do not use a personal
account.** Reading many channels from one account carries a real ban risk under
Telegram's terms, and a ban on a personal account means losing your own
Telegram, not just the product.

The collector is built to keep that risk low:

- **Read-only** — never sends, reacts, or joins groups. All delivery goes
  through the Bot API, which is free and fully within Telegram's terms.
- **Joins are queued and rate-limited** (`MAX_CHANNEL_JOINS_PER_DAY`, default
  10, spaced 5 minutes apart). Join rate is the strongest ban signal there is,
  so a user adding a channel enqueues it rather than triggering an immediate
  join.
- **FloodWait is obeyed**, never retried through.
- `channels.account_id` exists from day one so a second monitoring account can
  be added without a migration — for the ~500-channels-per-account ceiling, or
  as failover.

The session file under `sessions/` is equivalent to full access to that
account. It is gitignored; back it up encrypted and never share it.

---

## Cost controls

Everything that can spend money is capped in [config.py](oppfilter/config.py):

| Setting | Default | What it protects against |
|---|---|---|
| `DAILY_USD_BUDGET` | 5.00 | A runaway channel emptying the account |
| `EXTRACT_BATCH_SIZE` | 25 | Static prompt overhead per post |
| `SHORTLIST_SIZE` | 8 | Ranker prompt size — the main per-user cost driver |
| `USE_BATCH_API` | true | Half price; correct for a daily digest |
| `MAX_MESSAGES_PER_CHANNEL` | 40 | A new channel dumping months of backlog |

Every Claude call writes to `ai_usage`. Check real spend with `make spend`, and
re-measure unit cost any time with `make cost`.

A lapsed subscriber is filtered out in `matcher.entitled_users()` **before** the
ranker runs, so an expired subscription costs exactly zero per day. Their
profile and channel subscriptions are kept, so resubscribing is a status flip
rather than a re-onboarding.

---

## Billing

Telegram **requires** digital goods sold in bots to transact in Stars (`XTR`);
an external processor would breach the bot terms. Notes that shape the
implementation:

- `subscription_period` must be exactly **2592000** (30 days) — the only value
  Telegram accepts. So the monthly plan is a true recurring subscription and
  the quarterly plan is a one-off invoice granting 90 days.
- `pre_checkout_query` must be answered **within 10 seconds** or the payment
  fails.
- Payments are idempotent on `telegram_payment_charge_id`, because Telegram
  sends a fresh `successful_payment` for every renewal.
- Payouts go through Fragment to a TON wallet: **minimum 1,000 Stars**, and each
  batch is locked for **21 days** after it is earned. Early API bills come out
  of pocket before any payout clears.
- Stars pay out at roughly **$0.013 each** when bought on desktop but only
  **~$0.009** when bought in the iOS/Android app (Apple and Google take 30%).
  Most of this audience buys in-app, so price against $0.009. The default
  199 ⭐/month is ≈ $1.79 net.

---

## Development

```bash
make test     # 51 tests, incl. 14 DB-backed age-filter tests
make lint     # undefined names and unused imports
make cost     # measure real $/1,000 posts
make psql     # database shell
make reset    # drop everything and start clean (destructive)
```

Source is mounted into the containers by
[docker-compose.override.yml](docker-compose.override.yml), so edits take effect
without a rebuild. The override is local-only and never deployed.

The age filter has the most test coverage on purpose — "an age-ineligible user
is never notified" is a hard product requirement, it is enforced in SQL rather
than by a model, and it deliberately **fails closed**: a user whose birth year
we don't know is excluded from every post that states an age range.

---

## Project layout

```
oppfilter/
├── config.py       every cost and safety knob, in one place
├── models.py       schema; PostAnalysis is 1:1 with Post — the whole trick
├── taxonomy.py     the 32-slug vocabulary both sides of the match speak
├── llm.py          Anthropic client, spend accounting, defensive JSON parsing
├── collector.py    MTProto reader + join rate limiter + FloodWait backoff
├── extractor.py    once per post; terse rejects; Batch API
├── matcher.py      free SQL shortlist, incl. the hard age gate
├── ranker.py       one small call per user per digest
├── profiles.py     bio/CV -> structured profile + tags (once, at onboarding)
├── digest.py       per-user orchestration and the on-demand backfill
├── notifier.py     card rendering, HTML escaping, per-chat pacing
├── texts.py        all Ukrainian copy
├── worker.py       APScheduler: collect / extract / digest
└── bot/            aiogram: onboarding, menu, Stars billing
scripts/            login, seed, estimate_cost
tests/              51 tests
```

---

## The original prototype

[`prototype/`](prototype/) holds the original single-user script: a daily cron
job that reads 11 channels as *you*, judges them against a hardcoded profile,
and DMs you the survivors.

It still runs — `scripts/seed.py` reads `prototype/channels.py` and the
repo-root `state.json` to carry the channel list **and the per-channel
cursors** into the new database, so the product picks up where the script left
off instead of re-reading (and re-paying to analyse) months of backlog.

Your actual eligibility profile lives in `prototype/profile_local.py`, which is
gitignored — see `prototype/profile.py` for the template. `.env`, `run.log`
and `state.json` still live at the repo root, unchanged.

Run it as before:

```bash
source venv/bin/activate
python main.py
```

Note it needs Python ≥3.10 for the current `anthropic` SDK; the product runs on
3.12 inside Docker regardless of the host's Python.
