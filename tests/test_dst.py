from datetime import UTC, datetime
from zoneinfo import ZoneInfo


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
            moment = start.replace() + __import__("datetime").timedelta(hours=i)
            key = _slot_key(moment, tz, hours)
            if key is None:
                continue
            assert key not in seen
            seen.add(key)
        start = datetime(2026, 10, 24, 0, 5, tzinfo=UTC)
        seen = set()
        for i in range(24 * 4):
            moment = start + __import__("datetime").timedelta(hours=i)
            key = _slot_key(moment, tz, hours)
            if key is None:
                continue
            assert key not in seen
            seen.add(key)
