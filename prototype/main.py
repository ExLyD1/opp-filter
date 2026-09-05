"""
opp-filter main script.

Orchestrates: collector (fetch new Telegram channel messages) -> filter
(judge eligibility + interest via Claude) -> notifier (DM the ones that are
both eligible/unclear AND not low-interest, then send a daily summary).

Meant to be run once a day via cron (Linux/Mac) or Task Scheduler (Windows).
One message failing (API error, parse error, send error) should never kill
the whole run -- errors are logged and the script moves on.

Usage:
    python main.py
"""

import logging
import os
import sys
import time
from pathlib import Path

from anthropic import Anthropic
from dotenv import load_dotenv

from prototype import collector, notifier
from prototype.channels import CHANNELS
from prototype.filter import BATCH_SIZE, chunk, judge_eligibility_batch

# One level up from this package: repo root, where .env, run.log and
# state.json have always lived.
ROOT = Path(__file__).resolve().parent.parent
LOG_PATH = ROOT / "run.log"

FORWARD_VERDICTS = {"eligible", "unclear"}

# Opportunities tagged "low" interest_match (volunteering, camps, speaking
# clubs, and other categories outside entrepreneurship/business/leadership/
# tech -- see profile.py's INTEREST FILTER) are filtered out entirely, even
# if otherwise eligible. Only "high" and "medium" get forwarded.
FILTERED_INTEREST_LEVELS = {"low"}

# Small delay between Claude API calls (one per batch, not per message) to
# be gentle on rate limits.
FILTER_CALL_DELAY_SECONDS = 0.5


def setup_logging() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(message)s",
        handlers=[
            logging.FileHandler(LOG_PATH, encoding="utf-8"),
            logging.StreamHandler(sys.stdout),
        ],
    )


def load_config() -> dict:
    load_dotenv(ROOT / ".env")

    required = ["TG_API_ID", "TG_API_HASH", "BOT_TOKEN", "MY_USER_ID", "ANTHROPIC_API_KEY"]
    missing = [key for key in required if not os.environ.get(key)]
    if missing:
        logging.error(
            "Missing required .env values: %s. Copy .env.example to .env and fill them in.",
            ", ".join(missing),
        )
        sys.exit(1)

    return {
        "tg_api_id": int(os.environ["TG_API_ID"]),
        "tg_api_hash": os.environ["TG_API_HASH"],
        "bot_token": os.environ["BOT_TOKEN"],
        "my_user_id": os.environ["MY_USER_ID"],
        "anthropic_api_key": os.environ["ANTHROPIC_API_KEY"],
    }


def main() -> None:
    setup_logging()
    logging.info("=== opp-filter run started ===")

    config = load_config()

    logging.info("Fetching new messages from %d channels...", len(CHANNELS))
    try:
        messages, updated_state = collector.fetch_new_messages(
            config["tg_api_id"], config["tg_api_hash"], CHANNELS
        )
    except Exception:
        logging.exception("Collector failed entirely -- aborting run without saving state.")
        sys.exit(1)

    logging.info("Fetched %d new message(s) to evaluate.", len(messages))

    anthropic_client = Anthropic(api_key=config["anthropic_api_key"])

    checked = 0
    forwarded = 0

    batches = chunk(messages, BATCH_SIZE)
    logging.info(
        "Evaluating %d message(s) in %d batch(es) of up to %d.",
        len(messages),
        len(batches),
        BATCH_SIZE,
    )

    for batch in batches:
        batch_texts = [m["text"] for m in batch]

        try:
            verdicts = judge_eligibility_batch(anthropic_client, batch_texts)
        except Exception:
            # One batch failing should never kill the whole run -- skip it
            # and move to the next batch (these messages just won't be
            # forwarded this run; they'll be re-fetched next run only if
            # state wasn't advanced past them, which it will be, so log
            # loudly here).
            logging.exception(
                "Unexpected error evaluating a batch of %d message(s) -- skipping batch.",
                len(batch),
            )
            checked += len(batch)
            continue

        time.sleep(FILTER_CALL_DELAY_SECONDS)

        for msg, verdict_data in zip(batch, verdicts, strict=False):
            checked += 1
            channel = msg["channel"]
            message_id = msg["message_id"]
            verdict = verdict_data["verdict"]
            reason = verdict_data["reason"]
            interest_match = verdict_data.get("interest_match", "medium")

            try:
                logging.info(
                    "[%s/%s] verdict=%s interest=%s reason=%s",
                    channel,
                    message_id,
                    verdict,
                    interest_match,
                    reason,
                )

                should_forward = (
                    verdict in FORWARD_VERDICTS
                    and interest_match not in FILTERED_INTEREST_LEVELS
                )

                if should_forward:
                    sent = notifier.send_opportunity(
                        bot_token=config["bot_token"],
                        user_id=config["my_user_id"],
                        channel=channel,
                        message_id=message_id,
                        verdict=verdict,
                        summary_uk=verdict_data.get("summary_uk", ""),
                        description_uk=verdict_data.get("description_uk", ""),
                        age_range=verdict_data.get("age_range", ""),
                        dates=verdict_data.get("dates", ""),
                        format_location=verdict_data.get("format_location", ""),
                        interest_match=interest_match,
                        reason=reason,
                    )
                    if sent:
                        forwarded += 1
                    else:
                        logging.warning(
                            "Failed to send DM for %s/%s (will not retry this run).",
                            channel,
                            message_id,
                        )

            except Exception:
                # One message's notify step failing should never kill the run.
                logging.exception(
                    "Unexpected error notifying for message %s/%s -- skipping it.",
                    channel,
                    message_id,
                )
                continue

    # Save state only after processing completes, so a mid-run crash doesn't
    # mark messages as "seen" without having actually processed them.
    collector.save_state(updated_state)
    logging.info("State saved.")

    summary_sent = notifier.send_daily_summary(
        config["bot_token"], config["my_user_id"], checked, forwarded
    )
    if not summary_sent:
        logging.warning("Failed to send daily summary DM.")

    logging.info(
        "=== opp-filter run finished: checked=%d forwarded=%d ===", checked, forwarded
    )


if __name__ == "__main__":
    main()
