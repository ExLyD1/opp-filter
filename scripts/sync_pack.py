"""
Subscribe existing pack users to newly imported shared-pack channels.

    docker compose run --rm worker python -m scripts.sync_pack

Onboarding subscribes a user to every shared channel that exists *at that
moment*. When the founder later adds channels to the pack (via
scripts/import_folder.py), users who joined earlier would otherwise never see
them. Run this after every pack import.

The pack is on by default for everyone, so this covers every user with a
profile. Pack channels cannot be removed individually in the bot, so there is
no risk of re-adding something a user deliberately dropped.

Costs nothing: user_channels rows are just pointers at channels that are
already being collected and extracted once for everybody.
"""

from __future__ import annotations

import asyncio

from sqlalchemy import select

from oppfilter.db import session_scope
from oppfilter.models import User
from oppfilter.packs import pack_size, subscribe_to_pack


async def main() -> None:
    async with session_scope() as session:
        total = await pack_size(session)
        if not total:
            print("no shared-pack channels — run scripts/import_folder.py first")
            return

        user_ids = list(
            (await session.execute(select(User.id).order_by(User.id))).scalars()
        )
        if not user_ids:
            print(f"{total} pack channel(s), but no users yet")
            return

        added = 0
        for user_id in user_ids:
            _, new = await subscribe_to_pack(session, user_id)
            added += new

        print(
            f"{total} pack channel(s), {len(user_ids)} user(s) "
            f"— added {added} subscription(s)"
        )


if __name__ == "__main__":
    asyncio.run(main())
