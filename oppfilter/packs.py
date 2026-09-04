"""
The shared channel pack.

Subscribing costs nothing: the pack's channels are already being collected and
extracted once for everybody, so a user_channels row is a pointer at work
already paid for. That is exactly why the pack can be on by default rather
than something a new user has to opt into -- there is no per-subscriber cost
to defend against.
"""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from oppfilter.models import Channel, UserChannel

log = logging.getLogger(__name__)


async def subscribe_to_pack(session: AsyncSession, user_id: int) -> tuple[int, int]:
    """
    Subscribe a user to every shared-pack channel they don't already follow.

    Returns (total_pack_channels, newly_added). The total is what the bot tells
    the user it is watching; the added count is what sync_pack reports.
    Idempotent.
    """
    pack_ids = set(
        (
            await session.execute(
                select(Channel.id).where(Channel.is_shared_pack.is_(True))
            )
        ).scalars()
    )
    if not pack_ids:
        log.warning("no shared-pack channels — run scripts/import_folder.py")
        return 0, 0

    existing = set(
        (
            await session.execute(
                select(UserChannel.channel_id).where(UserChannel.user_id == user_id)
            )
        ).scalars()
    )
    missing = pack_ids - existing
    for channel_id in missing:
        session.add(UserChannel(user_id=user_id, channel_id=channel_id))

    return len(pack_ids), len(missing)


async def pack_size(session: AsyncSession) -> int:
    return len(
        list(
            (
                await session.execute(
                    select(Channel.id).where(Channel.is_shared_pack.is_(True))
                )
            ).scalars()
        )
    )
