"""
Collection: read new posts from monitored channels via MTProto.

This is the one component that can get an account banned, so its rules are
narrow and non-negotiable:

* **Read-only.** It never sends a message, never reacts, never joins a group.
  Everything users see goes out through the Bot API instead.
* **Public channels are read without joining.** Joining is reserved for the
  rare case where reading fails with ChannelPrivateError on a handle that
  resolved as a channel.
* **Joins are rate-limited and queued.**
* **FloodWait is obeyed, not retried.**
* **The account is dedicated.** A personal account id in PERSONAL_TG_IDS
  raises before any read.
"""

from __future__ import annotations

import asyncio
import logging
import random
from datetime import datetime, timedelta

from sqlalchemy import func, or_, select
from telethon import TelegramClient
from telethon.errors import (
    AuthKeyDuplicatedError,
    AuthKeyError,
    AuthKeyUnregisteredError,
    ChannelPrivateError,
    FloodWaitError,
    InviteRequestSentError,
    RPCError,
    SessionRevokedError,
    UserDeactivatedBanError,
    UserDeactivatedError,
    UsernameNotOccupiedError,
)
from telethon.sessions import StringSession
from telethon.tl.functions.channels import JoinChannelRequest

from oppfilter.clock import now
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
    WorkerState,
)

log = logging.getLogger(__name__)

MAX_RESOLVE_PER_SWEEP = 5
GLOBAL_COOLDOWN_KEY = "collect_cooldown_until"
MONITOR_CONNECTED_KEY = "monitor_connected"
AUTH_INCIDENT_KEY = "monitor_auth_incident"

# Process-wide persistent client, owned by the worker.
_client: TelegramClient | None = None
_monitor_connected = False
_auth_incident = False
_reconnect_delay = 1.0

FATAL_AUTH = (
    AuthKeyDuplicatedError,
    AuthKeyUnregisteredError,
    AuthKeyError,
    SessionRevokedError,
    UserDeactivatedError,
    UserDeactivatedBanError,
)


def monitor_connected() -> bool:
    return _monitor_connected


def make_client() -> TelegramClient:
    settings = get_settings()
    kwargs = {}
    if settings.tg_device_model:
        kwargs["device_model"] = settings.tg_device_model
    if settings.tg_system_version:
        kwargs["system_version"] = settings.tg_system_version
    if settings.tg_app_version:
        kwargs["app_version"] = settings.tg_app_version
    if settings.tg_lang_code:
        kwargs["lang_code"] = settings.tg_lang_code
    if settings.tg_system_lang_code:
        kwargs["system_lang_code"] = settings.tg_system_lang_code
    elif settings.tg_lang_code:
        kwargs["system_lang_code"] = settings.tg_lang_code

    if settings.tg_session_string:
        session: StringSession | str = StringSession(settings.tg_session_string)
    else:
        session = settings.session_path
    return TelegramClient(session, settings.tg_api_id, settings.tg_api_hash, **kwargs)


async def _state_get(session, key: str) -> str | None:
    row = await session.get(WorkerState, key)
    return row.value if row else None


async def _state_set(session, key: str, value: str) -> None:
    row = await session.get(WorkerState, key)
    if row is None:
        session.add(WorkerState(key=key, value=value))
    else:
        row.value = value


async def _record_flood_wait(session, channel: Channel, seconds: int) -> None:
    channel.backoff_until = now() + timedelta(seconds=seconds + 5)
    channel.error = f"FloodWait {seconds}s"
    log.warning("flood wait %ss on %s -- backing off", seconds, channel.tg_handle)


async def _guard_personal_account(client) -> None:
    settings = get_settings()
    ids = settings.personal_tg_id_list
    if not ids:
        return
    me = await client.get_me()
    if me is not None and getattr(me, "id", None) in ids:
        raise RuntimeError("personal account must not be used for monitoring")


async def drain_join_queue(client) -> int:
    """Join at most one PENDING_JOIN channel, under the daily cap, with jitter."""
    settings = get_settings()
    async with session_scope() as session:
        since = now() - timedelta(days=1)
        joins_today = await session.scalar(
            select(func.count(ChannelJoinLog.id)).where(
                ChannelJoinLog.joined_at >= since, ChannelJoinLog.ok.is_(True)
            )
        )
        if (joins_today or 0) >= settings.max_channel_joins_per_day:
            log.info("daily join cap reached (%s) -- queue waits", joins_today)
            return 0

        last = await session.scalar(select(func.max(ChannelJoinLog.joined_at)))
        jitter = random.uniform(0.7, 1.3)
        wait = settings.seconds_between_joins * jitter
        if last and (now() - last).total_seconds() < wait:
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
            channel.status = FAILED
            channel.error = f"{type(e).__name__}: {e}"
            session.add(ChannelJoinLog(channel_id=channel.id, ok=False, error=str(e)))
            log.info("cannot join %s: %s", channel.tg_handle, e)
            return 0
        except FATAL_AUTH:
            raise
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


async def resolve_pending_channels(client) -> int:
    """Verify user-added handles via get_entity only. Never joins."""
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
            except FATAL_AUTH:
                raise
            except (ChannelPrivateError, ValueError, RPCError) as e:
                channel.status = FAILED
                channel.error = f"{type(e).__name__}: {e}"
                log.info("cannot resolve %s: %s", channel.tg_handle, e)
                continue

            if not getattr(entity, "broadcast", False):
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


async def _pause_between_reads() -> None:
    settings = get_settings()
    delay = random.uniform(
        settings.seconds_between_channel_reads_min,
        settings.seconds_between_channel_reads_max,
    )
    await asyncio.sleep(delay)


async def collect(client) -> int:
    """One sweep over all monitored channels. Public channels are never joined."""
    settings = get_settings()
    stored = 0
    current = now()
    flood_waits = 0
    abort_sweep = False

    async with session_scope() as session:
        cooldown = await _state_get(session, GLOBAL_COOLDOWN_KEY)
        if cooldown:
            try:
                until = datetime.fromisoformat(cooldown)
            except ValueError:
                until = None
            if until is not None and until > current:
                log.warning("collector in global cool-down until %s", cooldown)
                return 0

        channels = list(
            (
                await session.execute(
                    select(Channel).where(
                        Channel.status == MONITORED,
                        or_(
                            Channel.backoff_until.is_(None),
                            Channel.backoff_until <= current,
                        ),
                    )
                )
            ).scalars()
        )

        for i, channel in enumerate(channels):
            if abort_sweep:
                break
            if i:
                await _pause_between_reads()
            try:
                entity = await client.get_entity(channel.tg_handle)
            except FloodWaitError as e:
                flood_waits += 1
                await _record_flood_wait(session, channel, e.seconds)
                if e.seconds >= 60:
                    abort_sweep = True
                if flood_waits >= 3:
                    abort_sweep = True
                    await _state_set(
                        session,
                        GLOBAL_COOLDOWN_KEY,
                        (now() + timedelta(minutes=30)).isoformat(),
                    )
                continue
            except ChannelPrivateError as e:
                # Membership is required. Queue a join; do not join inline.
                channel.status = PENDING_JOIN
                channel.error = f"{type(e).__name__}: {e}"
                log.info("channel %s requires membership -- queued", channel.tg_handle)
                continue
            except FATAL_AUTH:
                raise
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
                    limit=settings.max_messages_per_channel,
                ):
                    if not message.text:
                        continue
                    text = message.text
                    if len(text) > 20_000:
                        text = text[:20_000]
                    batch.append(
                        Post(
                            channel_id=channel.id,
                            tg_message_id=message.id,
                            raw_text=text,
                            posted_at=message.date,
                        )
                    )
                    highest = max(highest, message.id)
            except FloodWaitError as e:
                flood_waits += 1
                await _record_flood_wait(session, channel, e.seconds)
                if e.seconds >= 60:
                    abort_sweep = True
                if flood_waits >= 3:
                    abort_sweep = True
                    await _state_set(
                        session,
                        GLOBAL_COOLDOWN_KEY,
                        (now() + timedelta(minutes=30)).isoformat(),
                    )
                continue
            except ChannelPrivateError as e:
                channel.status = PENDING_JOIN
                channel.error = f"{type(e).__name__}: {e}"
                continue
            except FATAL_AUTH:
                raise
            except RPCError as e:
                channel.error = f"fetch failed: {e}"
                log.warning("fetch failed for %s: %s", channel.tg_handle, e)
                continue

            if batch:
                try:
                    async with session.begin_nested():
                        session.add_all(batch)
                        await session.flush()
                    stored += len(batch)
                except Exception:
                    log.exception("could not store posts for %s", channel.tg_handle)
                    continue

            channel.last_seen_message_id = highest
            channel.last_collected_at = current
            channel.error = None

    log.info("collect: %d new post(s) from %d channel(s)", stored, len(channels))
    return stored


async def ensure_client(client=None):
    """Return a connected, authorised client, reconnecting with backoff."""
    global _client, _monitor_connected, _reconnect_delay, _auth_incident
    if client is not None:
        connected = True
        checker = getattr(client, "is_connected", None)
        if callable(checker):
            connected = checker()
        try:
            if not connected:
                await client.connect()
            if (
                hasattr(client, "is_user_authorized")
                and not await client.is_user_authorized()
            ):
                _monitor_connected = False
                _auth_incident = True
                return None
            await _guard_personal_account(client)
        except FATAL_AUTH as exc:
            _monitor_connected = False
            _auth_incident = True
            from oppfilter.session_guard import FatalSessionError, is_fatal_session_error

            if is_fatal_session_error(exc):
                raise FatalSessionError(exc) from exc
            return None
        _monitor_connected = True
        return client

    if _client is None:
        _client = make_client()

    delay = _reconnect_delay
    while True:
        try:
            if not _client.is_connected():
                await _client.connect()
            if not await _client.is_user_authorized():
                _monitor_connected = False
                _auth_incident = True
                log.error("monitoring account is not authorised")
                return None
            await _guard_personal_account(_client)
            _monitor_connected = True
            _reconnect_delay = 1.0
            _auth_incident = False
            return _client
        except FATAL_AUTH as exc:
            _monitor_connected = False
            _auth_incident = True
            log.error("monitoring account unauthorized/banned: %s", type(exc).__name__)
            from oppfilter.session_guard import FatalSessionError, is_fatal_session_error

            if is_fatal_session_error(exc):
                raise FatalSessionError(exc) from exc
            return None
        except RuntimeError:
            raise
        except Exception:
            _monitor_connected = False
            log.exception("monitor reconnect failed; sleeping %ss", delay)
            await asyncio.sleep(delay)
            delay = min(delay * 2, 60)
            _reconnect_delay = delay


async def close_client() -> None:
    global _client, _monitor_connected
    if _client is not None:
        try:
            await _client.disconnect()
        except Exception:
            log.exception("disconnect failed")
        _client = None
    _monitor_connected = False


async def run_collection(client=None, bot=None) -> int:
    """Sweep using a persistent client when the worker supplies one."""
    global _auth_incident
    from oppfilter.session_guard import (
        FatalSessionError,
        collection_paused,
        handle_fatal_session,
        is_fatal_session_error,
        notify_session_paused,
    )

    paused, reason = await collection_paused()
    if paused:
        await notify_session_paused(bot, reason or "session")
        return 0

    owned = client is None
    live = None
    try:
        live = await ensure_client(client)
        if live is None:
            if bot is not None and _auth_incident:
                from oppfilter.notify_admin import notify_admins

                await notify_admins(
                    bot,
                    "Monitoring account is unauthorized/banned. Collection stopped.",
                    dedup_key="monitor_auth",
                    min_interval=timedelta(minutes=30),
                )
            return 0
        await drain_join_queue(live)
        await resolve_pending_channels(live)
        n = await collect(live)
        async with session_scope() as session:
            await _state_set(session, MONITOR_CONNECTED_KEY, "1")
        return n
    except FatalSessionError as exc:
        await handle_fatal_session(exc.cause, client=live or client, bot=bot)
        return 0
    except Exception as exc:
        if is_fatal_session_error(exc):
            await handle_fatal_session(exc, client=live or client, bot=bot)
            return 0
        raise
    finally:
        # Persistent mode: do not disconnect between sweeps.
        if owned and client is None:
            pass
