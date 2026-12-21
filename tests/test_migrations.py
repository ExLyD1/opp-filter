"""Migrations apply on an empty DB. Data-preserving checks use create_all in other tests."""

from __future__ import annotations

import os
import subprocess

import asyncpg
import pytest

MIGRATE_DB = "oppfilter_migrate"


async def _ensure_scratch_database(test_url: str) -> None:
    """Create the scratch DB used for alembic up/down/up if it is missing.

    CI provisions only ``oppfilter_test``. Local runs previously depended on a
    pre-created ``oppfilter_migrate`` database.
    """
    dsn = test_url.replace("postgresql+asyncpg://", "postgresql://", 1)
    conn = await asyncpg.connect(dsn)
    try:
        exists = await conn.fetchval(
            "SELECT 1 FROM pg_database WHERE datname = $1", MIGRATE_DB
        )
        if not exists:
            await conn.execute(f'CREATE DATABASE "{MIGRATE_DB}"')
    finally:
        await conn.close()


@pytest.mark.asyncio
async def test_alembic_upgrade_downgrade_upgrade():
    url = os.environ["DATABASE_URL"]
    await _ensure_scratch_database(url)
    env = os.environ.copy()
    env["DATABASE_URL"] = url.replace("/oppfilter_test", f"/{MIGRATE_DB}")
    subprocess.check_call(["alembic", "upgrade", "head"], env=env)
    subprocess.check_call(["alembic", "downgrade", "base"], env=env)
    subprocess.check_call(["alembic", "upgrade", "head"], env=env)
