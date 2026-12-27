"""
Test fixtures.

DB tests run against a real Postgres rather than SQLite: the matcher leans on
ARRAY overlap (`&&`) and Postgres-specific index types, so an in-memory
substitute would test something other than what ships.

Run with DATABASE_URL pointing at the throwaway test database, so code under
test that opens its own `session_scope()` lands there too:

    DATABASE_URL=postgresql+asyncpg://oppfilter:oppfilter_dev@db:5432/oppfilter_test
"""

from __future__ import annotations

import os

# Settings() requires real secrets in production; tests never call out to
# Telegram or Anthropic, so a placeholder lets the suite be collected without
# a populated .env (this is what CI runs with). A real .env always wins --
# these are only defaults.
os.environ.setdefault("BOT_TOKEN", "123456:test-token")
os.environ.setdefault("TG_API_ID", "0")
os.environ.setdefault("TG_API_HASH", "test")
os.environ.setdefault("ANTHROPIC_API_KEY", "test")
os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+asyncpg://oppfilter:oppfilter_dev@localhost:5434/oppfilter_test",
)

import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from oppfilter import db as app_db
from oppfilter.config import get_settings
from oppfilter.models import Base

TEST_DB_URL = get_settings().database_url


def _guard() -> None:
    """Refuse to wipe anything that is not obviously a test database."""
    if "test" not in TEST_DB_URL:
        raise RuntimeError(
            f"refusing to run destructive tests against {TEST_DB_URL!r} -- "
            "point DATABASE_URL at a database whose name contains 'test'"
        )


@pytest_asyncio.fixture(scope="function")
async def session():
    """A clean schema per test, so ordering can never matter."""
    _guard()
    engine = create_async_engine(TEST_DB_URL)
    async with engine.begin() as conn:
        await conn.exec_driver_sql("DROP SCHEMA IF EXISTS analytics CASCADE")
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)

    maker = async_sessionmaker(engine, expire_on_commit=False)
    async with maker() as s:
        yield s

    await engine.dispose()

    # The app's module-level engine pools connections bound to whichever event
    # loop first used them. pytest-asyncio gives each test a fresh loop, so a
    # pooled connection reused across tests is tied to a closed loop and blows
    # up on teardown. Disposing it makes each test that calls session_scope()
    # open its own connections.
    await app_db.engine.dispose()


@pytest_asyncio.fixture(autouse=True)
async def _dispose_app_engine():
    """Drop pooled app connections so the next test gets a fresh event loop."""
    yield
    await app_db.engine.dispose()
