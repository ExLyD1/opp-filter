"""Read-only verification script paths, using the fake client."""

from __future__ import annotations

from scripts.verify_account import verify
from tests.fakes.telethon import FakeMe, FakeTelethonClient


async def test_unauthorized_exits_nonzero():
    client = FakeTelethonClient(authorized=False)
    code = await verify(client, check_channels=False)
    assert code == 1
    assert client.join_requests == []


async def test_authorized_prints_only_safe_fields(capsys):
    client = FakeTelethonClient(me=FakeMe(id=999, phone="380001112233", username="mon"))
    code = await verify(client, check_channels=False)
    out = capsys.readouterr().out
    assert code == 0
    assert "authorized: yes" in out
    assert "phone_last2: 33" in out
    assert "380001112233" not in out


async def test_personal_id_rejected(monkeypatch, capsys):
    monkeypatch.setenv("PERSONAL_TG_IDS", "555")
    from oppfilter.config import get_settings

    get_settings.cache_clear()
    client = FakeTelethonClient(me=FakeMe(id=555, phone="10000"))
    code = await verify(client, check_channels=False)
    assert code == 1
    get_settings.cache_clear()


async def test_floodwait_stops(session, capsys):
    from telethon.errors import FloodWaitError

    from oppfilter.models import Channel

    session.add(Channel(tg_handle="floodchan", is_shared_pack=True, status="monitored"))
    await session.commit()

    err = FloodWaitError(request=None, capture=9)
    err.seconds = 9
    client = FakeTelethonClient(errors={"floodchan": err})

    async def _sleep(_):
        return None

    code = await verify(client, sleep=_sleep, check_channels=True)
    out = capsys.readouterr().out
    assert code == 1
    assert "FLOOD" in out
