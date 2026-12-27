"""Only one worker may hold the Telegram session lock."""

from __future__ import annotations

from oppfilter.worker_lock import WorkerLock
from tests.conftest import TEST_DB_URL


async def test_two_connections_cannot_hold_the_worker_lock():
    first = WorkerLock(TEST_DB_URL)
    second = WorkerLock(TEST_DB_URL)
    try:
        assert await first.try_acquire() is True
        assert await second.try_acquire() is False
        await first.release()
        assert await second.try_acquire() is True
    finally:
        await first.release()
        await second.release()
