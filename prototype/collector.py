"""
Collector: uses Telethon (MTProto, logged in as your own Telegram account) to
fetch new messages from the monitored channels since the last run.

Keeps per-channel "last seen message id" in state.json so nothing is
re-processed across runs.
"""

import json
import os
from pathlib import Path

from telethon.errors import RPCError
from telethon.sync import TelegramClient

# One level up: repo root, where state.json and session.session have always
# lived -- unchanged by this module moving into the prototype package.
_ROOT = Path(__file__).resolve().parent.parent
STATE_PATH = _ROOT / "state.json"
SESSION_NAME = str(_ROOT / "session")

# Safety cap: don't pull more than this many messages per channel per run,
# even on the very first run. Prevents a huge backlog dump on first use --
# on a brand new state.json, channels can have months of history, and old
# digest/news posts just burn API calls for a "not_opportunity" verdict.
# Lower this further if channels post very frequently; raise it if you want
# a deeper first-run backfill and don't mind the extra API cost.
MAX_MESSAGES_PER_CHANNEL = 40


def load_state() -> dict:
    """Load {channel_username: last_seen_message_id} from state.json."""
    if not STATE_PATH.exists():
        return {}
    try:
        with open(STATE_PATH, encoding="utf-8") as f:
            return json.load(f)
    except (json.JSONDecodeError, OSError):
        # Corrupt or unreadable state file -- start fresh rather than crash.
        return {}


def save_state(state: dict) -> None:
    """Persist {channel_username: last_seen_message_id} to state.json."""
    tmp_path = STATE_PATH.with_suffix(".json.tmp")
    with open(tmp_path, "w", encoding="utf-8") as f:
        json.dump(state, f, indent=2, ensure_ascii=False)
    os.replace(tmp_path, STATE_PATH)


def fetch_new_messages(
    api_id: int, api_hash: str, channels: list[str]
) -> tuple[list[dict], dict]:
    """
    Connects to Telegram as the user account and fetches new messages
    (those with id > last seen) for each channel in `channels`.

    Returns (messages, updated_state) where messages is a list of dicts:
        {
            "channel": <username>,
            "message_id": <int>,
            "text": <str>,
            "date": <iso8601 str>,
        }
    and updated_state is the new {channel: last_seen_id} map (not yet saved --
    caller should call save_state() only after messages are fully processed,
    so a crash mid-run doesn't lose messages).
    """
    state = load_state()
    new_state = dict(state)
    all_messages: list[dict] = []

    with TelegramClient(SESSION_NAME, api_id, api_hash) as client:
        for channel in channels:
            last_seen_id = state.get(channel, 0)
            try:
                entity = client.get_entity(channel)
            except (ValueError, RPCError) as e:
                print(f"[collector] WARNING: could not resolve channel '{channel}': {e}")
                continue

            channel_messages = []
            try:
                # iter_messages returns newest-first by default; min_id excludes
                # anything at or below last_seen_id.
                for msg in client.iter_messages(
                    entity,
                    min_id=last_seen_id,
                    limit=MAX_MESSAGES_PER_CHANNEL,
                ):
                    if not msg.text:
                        continue
                    channel_messages.append(
                        {
                            "channel": channel,
                            "message_id": msg.id,
                            "text": msg.text,
                            "date": msg.date.isoformat() if msg.date else "",
                        }
                    )
            except RPCError as e:
                print(f"[collector] WARNING: failed fetching messages for '{channel}': {e}")
                continue

            if channel_messages:
                # Oldest first, so they get processed/forwarded in chronological order.
                channel_messages.reverse()
                highest_id = max(m["message_id"] for m in channel_messages)
                new_state[channel] = highest_id
                all_messages.extend(channel_messages)
            elif channel not in new_state:
                # First time seeing this channel with zero messages -- record 0
                # so we don't repeatedly resolve it in a weird state.
                new_state[channel] = last_seen_id

    return all_messages, new_state
