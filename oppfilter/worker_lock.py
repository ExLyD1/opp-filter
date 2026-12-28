"""Postgres session-level advisory lock so only one worker uses the Telegram session."""

from __future__ import annotations

import asyncio
import logging

import asyncpg

from oppfilter.config import get_settings

log = logging.getLogger(__name__)

# Fixed key: "oppfilter worker" as a stable bigint. Session-level, so it is
# released automatically if the process dies and the connection drops.
WORKER_LOCK_KEY = 0x4F505046574B
STANDBY_SECONDS = 60


def asyncpg_dsn(url: str | None = None) -> str:
    raw = url or get_settings().database_url
    return raw.replace("postgresql+asyncpg://", "postgresql://", 1)


class WorkerLock:
    """Holds one dedicated connection for the life of the process."""

    def __init__(self, dsn: str | None = None) -> None:
        self.dsn = asyncpg_dsn(dsn)
        self._conn: asyncpg.Connection | None = None

    async def try_acquire(self) -> bool:
        if self._conn is None or self._conn.is_closed():
            self._conn = await asyncpg.connect(self.dsn)
        got = await self._conn.fetchval("SELECT pg_try_advisory_lock($1)", WORKER_LOCK_KEY)
        if not got:
            await self._conn.close()
            self._conn = None
            return False
        return True

    async def wait_until_acquired(self, *, retry_seconds: float = STANDBY_SECONDS) -> None:
        while True:
            if await self.try_acquire():
                log.info("worker lock acquired")
                return
            log.info("another worker is active, standing by")
            await asyncio.sleep(retry_seconds)

    async def release(self) -> None:
        if self._conn is None:
            return
        try:
            if not self._conn.is_closed():
                await self._conn.execute("SELECT pg_advisory_unlock($1)", WORKER_LOCK_KEY)
        except Exception:
            log.exception("worker lock release failed")
        try:
            if not self._conn.is_closed():
                await self._conn.close()
        except Exception:
            log.exception("worker lock connection close failed")
        self._conn = None
