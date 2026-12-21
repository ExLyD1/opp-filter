"""Print AI spend and cost per entitled user for the last 7 and 30 days."""

from __future__ import annotations

import asyncio
from datetime import timedelta

from sqlalchemy import func, select
from sqlalchemy.orm import selectinload

from oppfilter.clock import now
from oppfilter.db import session_scope
from oppfilter.models import AiUsage, User


async def _window(session, days: int) -> tuple[float, int, float]:
    since = (now() - timedelta(days=days)).date()
    spend = float(
        await session.scalar(
            select(func.coalesce(func.sum(AiUsage.usd), 0)).where(AiUsage.day >= since)
        )
        or 0
    )
    users = list(
        (await session.execute(select(User).options(selectinload(User.profile)))).scalars()
    )
    entitled = sum(1 for user in users if user.is_entitled(now()))
    per = spend / entitled if entitled else 0.0
    return spend, entitled, per


async def main() -> None:
    async with session_scope() as session:
        print("day stage calls items tokens_in tokens_out usd")
        rows = list(
            (
                await session.execute(
                    select(AiUsage).order_by(AiUsage.day.desc(), AiUsage.stage)
                )
            ).scalars()
        )
        for row in rows:
            print(
                f"{row.day} {row.stage} {row.calls} {row.items} "
                f"{row.tokens_in} {row.tokens_out} {float(row.usd):.4f}"
            )
        for days in (7, 30):
            spend, entitled, per = await _window(session, days)
            print(
                f"last_{days}d spend=${spend:.4f} entitled={entitled} "
                f"cost_per_entitled=${per:.4f}"
            )


if __name__ == "__main__":
    asyncio.run(main())
