"""Create or update the Metabase read-only role. Prints no secrets."""

from __future__ import annotations

import asyncio
import os
import sys

import asyncpg

from oppfilter.analytics_views import VIEW_NAMES

ROLE = "metabase_ro"


def _dsn(url: str) -> str:
    return url.replace("postgresql+asyncpg://", "postgresql://", 1)


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _quote_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


async def create_readonly_role(
    database_url: str | None = None, password: str | None = None
) -> None:
    database_url = database_url or os.environ.get("DATABASE_URL") or ""
    password = password if password is not None else os.environ.get("METABASE_RO_PASSWORD")
    if not database_url:
        raise SystemExit("DATABASE_URL is required")
    if not password:
        raise SystemExit("METABASE_RO_PASSWORD is required")

    conn = await asyncpg.connect(_dsn(database_url))
    try:
        exists = await conn.fetchval("SELECT 1 FROM pg_roles WHERE rolname = $1", ROLE)
        if exists:
            await conn.execute(
                f"ALTER ROLE {_quote_ident(ROLE)} WITH LOGIN PASSWORD {_quote_literal(password)}"
            )
        else:
            await conn.execute(
                f"CREATE ROLE {_quote_ident(ROLE)} LOGIN PASSWORD {_quote_literal(password)}"
            )

        dbname = await conn.fetchval("SELECT current_database()")
        await conn.execute(
            f"GRANT CONNECT ON DATABASE {_quote_ident(dbname)} TO {_quote_ident(ROLE)}"
        )
        await conn.execute("REVOKE ALL ON SCHEMA analytics FROM PUBLIC")
        await conn.execute(f"REVOKE ALL ON SCHEMA public FROM {_quote_ident(ROLE)}")
        await conn.execute(f"GRANT USAGE ON SCHEMA analytics TO {_quote_ident(ROLE)}")
        for view in VIEW_NAMES:
            await conn.execute(f"GRANT SELECT ON analytics.{view} TO {_quote_ident(ROLE)}")
        tables = await conn.fetch(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        )
        for row in tables:
            await conn.execute(
                f"REVOKE ALL ON TABLE public.{_quote_ident(row['tablename'])} FROM {_quote_ident(ROLE)}"
            )
    finally:
        await conn.close()
    print("readonly role ready")


def main() -> None:
    asyncio.run(create_readonly_role())


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception:
        print("readonly role failed", file=sys.stderr)
        raise SystemExit(1) from None
