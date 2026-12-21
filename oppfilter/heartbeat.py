"""Persist last-ok / last-error for each worker job."""

from __future__ import annotations

from oppfilter.clock import now
from oppfilter.db import session_scope
from oppfilter.models import WorkerHeartbeat


async def mark_ok(job: str) -> None:
    async with session_scope() as session:
        row = await session.get(WorkerHeartbeat, job)
        if row is None:
            session.add(WorkerHeartbeat(job=job, last_ok_at=now(), last_error=None))
        else:
            row.last_ok_at = now()
            row.last_error = None


async def mark_error(job: str, error: str) -> None:
    async with session_scope() as session:
        row = await session.get(WorkerHeartbeat, job)
        if row is None:
            session.add(WorkerHeartbeat(job=job, last_ok_at=None, last_error=error[:500]))
        else:
            row.last_error = error[:500]
