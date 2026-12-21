from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from oppfilter.digest import run_digests
from oppfilter.models import FREE, UserChannel
from tests.clockutil import freeze_clock
from tests.factories import make_analysis, make_channel, make_post, make_profile, make_user
from tests.fakes.telegram import FakeBot


def _slot_key(utc_dt: datetime, tz: str, hours: list[int]) -> tuple | None:
    local = utc_dt.astimezone(ZoneInfo(tz))
    if local.hour in hours:
        return (local.date(), local.hour)
    return None


def test_dst_walk_kyiv_and_vienna():
    hours = [8, 20]
    for tz in ("Europe/Kyiv", "Europe/Vienna"):
        seen = set()
        start = datetime(2026, 3, 28, 0, 5, tzinfo=UTC)
        for i in range(24 * 4):
            moment = start.replace() + timedelta(hours=i)
            key = _slot_key(moment, tz, hours)
            if key is None:
                continue
            assert key not in seen
            seen.add(key)
        start = datetime(2026, 10, 24, 0, 5, tzinfo=UTC)
        seen = set()
        for i in range(24 * 4):
            moment = start + timedelta(hours=i)
            key = _slot_key(moment, tz, hours)
            if key is None:
                continue
            assert key not in seen
            seen.add(key)


async def test_dst_digest_sends_each_slot_once(session, monkeypatch):
    monkeypatch.setattr("oppfilter.notifier.SECONDS_BETWEEN_MESSAGES", 0)
    channel = make_channel("dstchan")
    session.add(channel)
    await session.flush()
    user = make_user(telegram_id=8801, status=FREE)
    user.tz = "Europe/Kyiv"
    user.digest_hours = [8, 20]
    session.add(user)
    await session.flush()
    session.add(make_profile(user.id))
    session.add(UserChannel(user_id=user.id, channel_id=channel.id))
    await session.commit()

    sent_slots = []
    start = datetime(2026, 3, 28, 0, 5, tzinfo=UTC)
    for i in range(24 * 4):
        moment = start + timedelta(hours=i)
        freeze_clock(monkeypatch, moment)
        local = moment.astimezone(ZoneInfo("Europe/Kyiv"))
        if local.hour not in (8, 20):
            continue
        post = make_post(channel.id, message_id=1000 + i, posted_at=moment)
        session.add(post)
        await session.flush()
        session.add(make_analysis(post.id, title=f"DST {i}"))
        await session.commit()
        bot = FakeBot()
        await run_digests(bot)
        if bot.texts:
            sent_slots.append((local.date(), local.hour))
    assert len(sent_slots) == len(set(sent_slots))
    assert sent_slots
