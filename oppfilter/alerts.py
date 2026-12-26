"""Worker-to-admin alerts, rate-limited to one per type per 6 hours."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import func, select

from oppfilter.clock import now
from oppfilter.config import get_settings
from oppfilter.db import session_scope
from oppfilter.llm import spent_today
from oppfilter.models import FAILED, Channel, ExtractionBatch, Post, PostAnalysis
from oppfilter.notify_admin import notify_admins

ALERT_INTERVAL = timedelta(hours=6)


async def push_health_alerts(bot) -> int:
    settings = get_settings()
    sent = 0
    async with session_scope() as session:
        failed = (
            await session.scalar(
                select(func.count(Channel.id)).where(Channel.status == FAILED)
            )
            or 0
        )
        total = await session.scalar(select(func.count(Channel.id))) or 0
        spend = await spent_today(session)
        oldest_pending = await session.scalar(
            select(func.min(Post.fetched_at)).where(
                ~Post.id.in_(select(PostAnalysis.post_id))
            )
        )
        open_batches = (
            await session.scalar(
                select(func.count(ExtractionBatch.id)).where(
                    ExtractionBatch.status == "in_progress"
                )
            )
            or 0
        )

    if spend >= settings.daily_usd_budget:
        sent += await notify_admins(
            bot,
            f"Daily AI budget reached (${spend:.2f} / ${settings.daily_usd_budget:.2f}). Pipeline paused.",
            dedup_key=f"budget:{now().date().isoformat()}",
            min_interval=timedelta(days=1),
        )
    if failed > 5:
        sent += await notify_admins(
            bot,
            f"{failed} channels are FAILED.",
            dedup_key="failed_channels",
            min_interval=ALERT_INTERVAL,
        )
    if total > settings.soft_channel_alert_threshold:
        sent += await notify_admins(
            bot,
            f"Soft alert: {total} channels (threshold {settings.soft_channel_alert_threshold}).",
            dedup_key="soft_channels",
            min_interval=ALERT_INTERVAL,
        )
    if oldest_pending is not None and now() - oldest_pending > timedelta(hours=6):
        sent += await notify_admins(
            bot,
            "Extraction backlog older than 6 hours.",
            dedup_key="extract_backlog",
            min_interval=ALERT_INTERVAL,
        )
    if open_batches and oldest_pending is None:
        pass
    return sent
