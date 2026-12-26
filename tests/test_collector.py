"""Collector safety: no joins for public channels, FloodWait, persistent client."""

from __future__ import annotations

from datetime import timedelta

import pytest
from telethon.errors import ChannelPrivateError, FloodWaitError

from oppfilter import collector
from oppfilter.clock import now
from oppfilter.models import MONITORED, PENDING_JOIN, Channel, WorkerState
from tests.fakes.telethon import FakeEntity, FakeMe, FakeMessage, FakeTelethonClient


def _flood(seconds: int) -> FloodWaitError:
    err = FloodWaitError(request=None, capture=seconds)
    err.seconds = seconds
    return err


def _private() -> ChannelPrivateError:
    return ChannelPrivateError(request=None)


async def _add_channel(session, handle: str, status: str = MONITORED) -> Channel:
    ch = Channel(tg_handle=handle, status=status, is_shared_pack=True)
    session.add(ch)
    await session.commit()
    return ch


@pytest.fixture
def fake_client():
    return FakeTelethonClient(
        entities={
            "publicchan": FakeEntity(
                id=11, title="Public", username="publicchan", broadcast=True
            )
        },
        messages={"publicchan": [FakeMessage(id=5, text="grant for students")]},
    )


async def test_public_channel_is_read_without_join(session, fake_client, monkeypatch):
    await _add_channel(session, "publicchan")
    sleeps: list[float] = []

    async def _sleep(delay):
        sleeps.append(delay)

    monkeypatch.setattr(collector.asyncio, "sleep", _sleep)
    stored = await collector.collect(fake_client)
    assert stored == 1
    assert fake_client.join_requests == []
    join_calls = [c for c in fake_client.calls if c[0] == "request"]
    assert join_calls == []


async def test_private_channel_moves_to_pending_join(session, monkeypatch):
    await _add_channel(session, "secretchan")
    client = FakeTelethonClient(
        entities={"secretchan": FakeEntity(id=12, title="Secret", username="secretchan")},
        errors={"secretchan": _private()},
    )

    async def _sleep(delay):
        return None

    monkeypatch.setattr(collector.asyncio, "sleep", _sleep)
    await collector.collect(client)
    session.expire_all()
    from sqlalchemy import select

    ch = await session.scalar(select(Channel).where(Channel.tg_handle == "secretchan"))
    assert ch.status == PENDING_JOIN
    assert client.join_requests == []


async def test_floodwait_skips_channel_and_sets_backoff(session, monkeypatch):
    await _add_channel(session, "publicchan")
    client = FakeTelethonClient(
        entities={"publicchan": FakeEntity(id=11, title="Public", username="publicchan")},
        errors={"publicchan": _flood(12)},
    )

    async def _sleep(delay):
        return None

    monkeypatch.setattr(collector.asyncio, "sleep", _sleep)
    await collector.collect(client)
    from sqlalchemy import select

    ch = await session.scalar(select(Channel).where(Channel.tg_handle == "publicchan"))
    assert ch.backoff_until is not None
    assert ch.backoff_until > now()
    assert "FloodWait" in (ch.error or "")


async def test_three_floodwaits_abort_sweep(session, monkeypatch):
    for i in range(4):
        await _add_channel(session, f"chan{i}")
    entities = {
        f"chan{i}": FakeEntity(id=20 + i, title=f"c{i}", username=f"chan{i}")
        for i in range(4)
    }
    errors = {f"chan{i}": _flood(5) for i in range(4)}
    client = FakeTelethonClient(entities=entities, errors=errors)

    async def _sleep(delay):
        return None

    monkeypatch.setattr(collector.asyncio, "sleep", _sleep)
    await collector.collect(client)
    from sqlalchemy import select

    state = await session.get(WorkerState, collector.GLOBAL_COOLDOWN_KEY)
    assert state is not None
    reads = [c for c in client.calls if c[0] == "get_entity"]
    assert len(reads) == 3


async def test_random_delays_are_called_between_reads(session, fake_client, monkeypatch):
    await _add_channel(session, "publicchan")
    await _add_channel(session, "otherchan")
    fake_client.entities["otherchan"] = FakeEntity(
        id=13, title="Other", username="otherchan"
    )
    fake_client.messages["otherchan"] = []
    sleeps: list[float] = []

    async def _sleep(delay):
        sleeps.append(delay)

    monkeypatch.setattr(collector.asyncio, "sleep", _sleep)
    monkeypatch.setattr(collector.random, "uniform", lambda a, b: 2.5)
    await collector.collect(fake_client)
    assert 2.5 in sleeps


async def test_personal_account_guard(monkeypatch):
    client = FakeTelethonClient(me=FakeMe(id=111))
    monkeypatch.setenv("PERSONAL_TG_IDS", "111")
    from oppfilter.config import get_settings

    get_settings.cache_clear()
    with pytest.raises(RuntimeError, match="personal account"):
        await collector._guard_personal_account(client)
    get_settings.cache_clear()


async def test_one_connect_for_n_sweeps(session, fake_client, monkeypatch):
    await _add_channel(session, "publicchan")

    async def _sleep(delay):
        return None

    monkeypatch.setattr(collector.asyncio, "sleep", _sleep)
    await fake_client.connect()
    await collector.run_collection(client=fake_client)
    await collector.run_collection(client=fake_client)
    await collector.run_collection(client=fake_client)
    # run_collection with an injected client does not connect again if already connected
    assert fake_client.connect_count == 1
    assert fake_client.disconnect_count == 0


async def test_reconnect_after_drop(fake_client):
    await fake_client.connect()
    fake_client.connected = False
    live = await collector.ensure_client(fake_client)
    assert live is fake_client
    assert fake_client.connect_count == 2


async def test_admin_notified_once_per_auth_incident(monkeypatch):
    from oppfilter.notify_admin import notify_admins, reset_dedup
    from tests.fakes.telegram import FakeBot

    reset_dedup()
    monkeypatch.setenv("ADMIN_IDS", "42")
    from oppfilter.config import get_settings

    get_settings.cache_clear()
    bot = FakeBot()
    client = FakeTelethonClient(authorized=False)
    await collector.run_collection(client=client, bot=bot)
    await collector.run_collection(client=client, bot=bot)
    assert len(bot.texts) == 1
    # Direct plumbing: same dedup key within the interval stays silent.
    await notify_admins(
        bot,
        "again",
        dedup_key="monitor_auth",
        min_interval=timedelta(minutes=30),
    )
    assert len(bot.texts) == 1
    get_settings.cache_clear()
    reset_dedup()


async def test_resolve_pending_never_joins(session):
    ch = Channel(tg_handle="userchan", status="pending_resolve", is_shared_pack=False)
    session.add(ch)
    await session.commit()
    client = FakeTelethonClient(
        entities={
            "userchan": FakeEntity(id=99, title="User", username="userchan", broadcast=True)
        }
    )
    n = await collector.resolve_pending_channels(client)
    assert n == 1
    assert client.join_requests == []
