"""Migrations apply on an empty DB. Data-preserving checks use create_all in other tests."""

from __future__ import annotations

import os
import subprocess

import pytest


@pytest.mark.asyncio
async def test_alembic_upgrade_downgrade_upgrade():
    url = os.environ["DATABASE_URL"]
    env = os.environ.copy()
    env["DATABASE_URL"] = url.replace("/oppfilter_test", "/oppfilter_migrate")
    subprocess.check_call(["alembic", "upgrade", "head"], env=env)
    subprocess.check_call(["alembic", "downgrade", "base"], env=env)
    subprocess.check_call(["alembic", "upgrade", "head"], env=env)
