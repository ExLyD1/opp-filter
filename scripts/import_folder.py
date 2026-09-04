"""
Import a Telegram chat-folder invite (t.me/addlist/...) into the shared pack.

    docker compose run --rm worker python -m scripts.import_folder \
        https://t.me/addlist/lRrGHIJKHSxlYWYy

Resolving an addlist link needs MTProto -- the web page shows only a count, not
the channels -- so this uses the monitoring session.

**It does not join anything.** Public channels can be read without membership,
so they go straight in as `monitored`. Only channels with no public username
need a join, and those are queued for the rate-limited drainer in collector.py
rather than joined in a burst here. Adding 70+ channels to an account at once
is precisely the pattern that gets accounts flagged.

Idempotent: re-running adds only what is new and re-flags what changed.
"""

from __future__ import annotations

import asyncio
import re
import sys

from sqlalchemy import select
from telethon.tl.functions.chatlists import CheckChatlistInviteRequest

from oppfilter.collector import make_client
from oppfilter.db import session_scope
from oppfilter.models import MONITORED, MTPROTO, PENDING_JOIN, Channel

SLUG_RE = re.compile(r"(?:t\.me/addlist/)?([A-Za-z0-9_-]+)/?$")


def parse_slug(arg: str) -> str:
    match = SLUG_RE.search(arg.strip())
    if not match:
        raise SystemExit(f"could not read a folder slug out of {arg!r}")
    return match.group(1)


async def main() -> None:
    if len(sys.argv) < 2:
        raise SystemExit(
            "usage: python -m scripts.import_folder <t.me/addlist/... or slug>"
        )
    slug = parse_slug(sys.argv[1])

    client = make_client()
    await client.connect()
    try:
        if not await client.is_user_authorized():
            raise SystemExit("monitoring account is not authorised -- run `make login`")

        result = await client(CheckChatlistInviteRequest(slug=slug))
        # Newer layers return TextWithEntities here rather than a plain string.
        raw_title = getattr(result, "title", None)
        title = getattr(raw_title, "text", raw_title) or "(already joined)"
        chats = list(getattr(result, "chats", []) or [])
        print(f'Folder: "{title}" -- {len(chats)} chat(s)\n')
    finally:
        await client.disconnect()

    added = updated = skipped = 0
    private: list[str] = []

    async with session_scope() as session:
        existing = {
            handle: channel
            for handle, channel in (
                await session.execute(select(Channel.tg_handle, Channel))
            ).all()
        }

        for chat in chats:
            # Groups and supergroups post discussion, not opportunities.
            if not getattr(chat, "broadcast", False):
                skipped += 1
                continue

            username = getattr(chat, "username", None)
            if not username:
                usernames = getattr(chat, "usernames", None) or []
                username = next(
                    (u.username for u in usernames if getattr(u, "active", True)), None
                )

            chat_title = getattr(chat, "title", None)

            if not username:
                # No public handle: readable only as a member, so it has to go
                # through the rate-limited join queue.
                private.append(chat_title or str(chat.id))
                handle = f"id:{chat.id}"
                status = PENDING_JOIN
            else:
                handle = username
                # Public: readable without joining. No join, no ban risk.
                status = MONITORED

            channel = existing.get(handle)
            if channel is None:
                session.add(
                    Channel(
                        tg_handle=handle,
                        tg_channel_id=getattr(chat, "id", None),
                        title=chat_title,
                        is_shared_pack=True,
                        monitoring_method=MTPROTO,
                        status=status,
                    )
                )
                added += 1
            else:
                channel.is_shared_pack = True
                channel.title = chat_title or channel.title
                channel.tg_channel_id = getattr(chat, "id", None)
                updated += 1

    print(f"  + {added} new channel(s)")
    print(f"  = {updated} already known (re-flagged as shared pack)")
    if skipped:
        print(f"  - {skipped} skipped (group/supergroup, not a channel)")
    if private:
        print(
            f"\n  ⚠️  {len(private)} channel(s) have no public username and were "
            "queued for joining\n     (10/day, spaced 5 min — see "
            "MAX_CHANNEL_JOINS_PER_DAY):"
        )
        for name in private[:10]:
            print(f"       • {name}")

    print("\nPublic channels are read without joining, so nothing was joined.")
    print("Existing users are NOT auto-subscribed — see scripts/sync_pack.py.")


if __name__ == "__main__":
    asyncio.run(main())
