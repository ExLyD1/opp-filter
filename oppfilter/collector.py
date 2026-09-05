"""
Collection: read new posts from monitored channels via MTProto.

This is the one component that can get an account banned, so its rules are
narrow and non-negotiable:

* **Read-only.** It never sends a message, never reacts, never joins a group.
  Everything users see goes out through the Bot API instead.
* **Joins are rate-limited and queued.** Join rate is the single strongest ban
  signal, so a user adding a channel enqueues it; it is joined later at a
  trickle, never on demand.
* **FloodWait is obeyed, not retried.** Telegram tells us exactly how long to
  wait; we record it and skip the channel until it passes.
* **The account is dedicated.** Not the founder's personal one -- a ban here
  costs the product, a ban on a personal account costs their Telegram.

`channels.account_id` exists so a second monitoring account can be introduced
without a migration, either to spread load under the per-account channel
ceiling or to fail over if one is banned.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select
from telethon import TelegramClient
from telethon.errors import (
    ChannelPrivateError,
    FloodWaitError,
    InviteRequestSentError,
    RPCError,
    UsernameNotOccupiedError,
)
from telethon.tl.functions.channels import JoinChannelRequest

from oppfilter.config import get_settings
from oppfilter.db import session_scope
from oppfilter.models import (
    FAILED,
    MONITORED,
    MTPROTO,
    PENDING_JOIN,
    PENDING_RESOLVE,
    Channel,
    ChannelJoinLog,
    Post,
)

log = logging.getLogger(__name__)
_settings = get_settings()

# Resolved per sweep, not all at once: a burst of user-added handles
# shouldn't turn one collector pass into a burst of MTProto lookups.
MAX_RESOLVE_PER_SWEEP = 5


def make_client() -> TelegramClient:
    return TelegramClient(
        _settings.session_path, _settings.tg_api_id, _settings.tg_api_hash
    )


async def _record_flood_wait(session, channel: Channel, seconds: int) -> None:
    channel.backoff_until = datetime.now(UTC) + timedelta(seconds=seconds + 5)
    channel.error = f"FloodWait {seconds}s"
    log.warning("flood wait %ss on %s -- backing off", seconds, channel.tg_handle)


async def drain_join_queue(client: TelegramClient) -> int:
    """
    Join at most one queued channel per call, and only under the daily cap.

    One per call, spaced by the scheduler, is deliberately timid. Bulk joining
    is what gets accounts flagged, and there is no product reason to be fast
    here -- a channel added today being live within the hour is fine.
    """
    async with session_scope() as session:
        since = datetime.now(UTC) - timedelta(days=1)
        joins_today = await session.scalar(
            select(func.count(ChannelJoinLog.id)).where(
                ChannelJoinLog.joined_at >= since, ChannelJoinLog.ok.is_(True)
            )
        )
        if (joins_today or 0) >= _settings.max_channel_joins_per_day:
            log.info("daily join cap reached (%s) -- queue waits", joins_today)
            return 0

        last = await session.scalar(select(func.max(ChannelJoinLog.joined_at)))
        if last and (datetime.now(UTC) - last).total_seconds() < (
            _settings.seconds_between_joins
        ):
            return 0

        channel = await session.scalar(
            select(Channel)
            .where(
                Channel.status == PENDING_JOIN,
                Channel.monitoring_method == MTPROTO,
            )
            .order_by(Channel.created_at)
            .limit(1)
        )
        if channel is None:
            return 0

        try:
            entity = await client.get_entity(channel.tg_handle)
            await client(JoinChannelRequest(entity))
        except FloodWaitError as e:
            await _record_flood_wait(session, channel, e.seconds)
            session.add(
                ChannelJoinLog(channel_id=channel.id, ok=False, error=f"flood {e.seconds}s")
            )
            return 0
        except (
            ChannelPrivateError,
            UsernameNotOccupiedError,
            InviteRequestSentError,
            ValueError,
        ) as e:
            # Private, non-existent, or approval-gated. Not something retrying
            # fixes -- mark it so the bot can tell the user to add the bot as
            # an admin instead.
            channel.status = FAILED
            channel.error = f"{type(e).__name__}: {e}"
            session.add(ChannelJoinLog(channel_id=channel.id, ok=False, error=str(e)))
            log.info("cannot join %s: %s", channel.tg_handle, e)
            return 0
        except RPCError as e:
            channel.error = f"{type(e).__name__}: {e}"
            session.add(ChannelJoinLog(channel_id=channel.id, ok=False, error=str(e)))
            return 0

        channel.status = MONITORED
        channel.tg_channel_id = getattr(entity, "id", None)
        channel.title = getattr(entity, "title", None)
        channel.error = None
        session.add(ChannelJoinLog(channel_id=channel.id, ok=True))
        log.info("joined %s", channel.tg_handle)
        return 1


async def resolve_pending_channels(client: TelegramClient) -> int:
    """
    Verify handles users have typed into the bot and start monitoring them.

    The bot itself never touches MTProto -- see bot/channels.py. It only
    records the handle; this is where it actually becomes a channel we read,
    so that exactly one process ever opens the monitoring session.
    """
    resolved = 0
    async with session_scope() as session:
        pending = list(
            (
                await session.execute(
                    select(Channel)
                    .where(Channel.status == PENDING_RESOLVE)
                    .order_by(Channel.created_at)
                    .limit(MAX_RESOLVE_PER_SWEEP)
                )
            ).scalars()
        )

        for channel in pending:
            try:
                entity = await client.get_entity(channel.tg_handle)
            except FloodWaitError as e:
                await _record_flood_wait(session, channel, e.seconds)
                continue
            except (ChannelPrivateError, ValueError, RPCError) as e:
                channel.status = FAILED
                channel.error = f"{type(e).__name__}: {e}"
                log.info("cannot resolve %s: %s", channel.tg_handle, e)
                continue

            if not getattr(entity, "broadcast", False):
                # A group, a user, or a bot -- not a channel.
                channel.status = FAILED
                channel.error = "not a broadcast channel"
                continue

            channel.status = MONITORED
            channel.tg_channel_id = getattr(entity, "id", None)
            channel.title = getattr(entity, "title", None)
            channel.error = None
            resolved += 1
            log.info("resolved %s", channel.tg_handle)

    return resolved


async def collect(client: TelegramClient) -> int:
    """
    One sweep over all monitored channels. Returns new posts stored.

    Posts are written with UNIQUE(channel_id, tg_message_id), so a sweep that
    overlaps a previous one is a no-op rather than a duplicate charge --
    dedup is enforced by the database, not by hoping the cursor is right.
    """
    stored = 0
    now = datetime.now(UTC)

    async with session_scope() as session:
        channels = list(
            (
                await session.execute(
                    select(Channel).where(
                        Channel.status == MONITORED,
                        or_(
                            Channel.backoff_until.is_(None),
                            Channel.backoff_until <= now,
                        ),
                    )
                )
            ).scalars()
        )

        for channel in channels:
            try:
                entity = await client.get_entity(channel.tg_handle)
            except FloodWaitError as e:
                await _record_flood_wait(session, channel, e.seconds)
                continue
            except (ValueError, RPCError) as e:
                channel.error = f"resolve failed: {e}"
                log.warning("could not resolve %s: %s", channel.tg_handle, e)
                continue

            batch: list[Post] = []
            highest = channel.last_seen_message_id
            try:
                async for message in client.iter_messages(
                    entity,
                    min_id=channel.last_seen_message_id,
                    limit=_settings.max_messages_per_channel,
                ):
                    if not message.text:
                        continue
                    batch.append(
                        Post(
                            channel_id=channel.id,
                            tg_message_id=message.id,
                            raw_text=message.text,
                            posted_at=message.date,
                        )
                    )
                    highest = max(highest, message.id)
            except FloodWaitError as e:
                await _record_flood_wait(session, channel, e.seconds)
                continue
            except RPCError as e:
                channel.error = f"fetch failed: {e}"
                log.warning("fetch failed for %s: %s", channel.tg_handle, e)
                continue

            if batch:
                # A SAVEPOINT per channel, not session.rollback(): rolling
                # back the whole session here would also discard every
                # earlier channel's posts and cursor update in this sweep,
                # and expire the ORM objects underneath the loop still to
                # run. begin_nested() undoes only this channel's insert.
                try:
                    async with session.begin_nested():
                        session.add_all(batch)
                        await session.flush()
                    stored += len(batch)
                except Exception:
                    log.exception("could not store posts for %s", channel.tg_handle)
                    continue

            channel.last_seen_message_id = highest
            channel.last_collected_at = now
            channel.error = None

    log.info("collect: %d new post(s) from %d channel(s)", stored, len(channels))
    return stored


async def run_collection() -> int:
    """Entry point used by the scheduler: drain one join, then sweep."""
    client = make_client()
    # connect(), never start(): start() falls back to prompting for a phone
    # number on stdin, which in a daemon container hangs the worker forever.
    # Connect, check, and bail out loudly instead.
    await client.connect()
    try:
        if not await client.is_user_authorized():
            log.error(
                "monitoring account is not authorised -- run `make login` once "
                "(use the DEDICATED account, not a personal one)"
            )
            return 0
        await drain_join_queue(client)
        await resolve_pending_channels(client)
        return await collect(client)
    finally:
        await client.disconnect()
