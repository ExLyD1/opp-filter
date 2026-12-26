"""Admin stats queries. Numbers come from current tables and user_events."""

from __future__ import annotations

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from oppfilter.clock import now
from oppfilter.escaping import escape_html
from oppfilter.models import (
    ACTIVE,
    EXPIRED,
    FAILED,
    FREE,
    MONITORED,
    PENDING_JOIN,
    PENDING_RESOLVE,
    TRIAL,
    AiUsage,
    Channel,
    ExtractionBatch,
    FeedbackForm,
    Match,
    Payment,
    Post,
    PostAnalysis,
    User,
    UserEvent,
    WorkerHeartbeat,
)

WINDOWS = {
    "today": timedelta(days=1),
    "7d": timedelta(days=7),
    "30d": timedelta(days=30),
    "all": None,
    "day": timedelta(days=1),
    "week": timedelta(days=7),
    "month": timedelta(days=30),
}

PERIOD_ALIASES = {
    "day": "today",
    "week": "7d",
    "month": "30d",
    "all": "all",
    "today": "today",
    "7d": "7d",
    "30d": "30d",
}

PERIOD_LABELS = {
    "today": "день",
    "day": "день",
    "7d": "тиждень",
    "week": "тиждень",
    "30d": "місяць",
    "month": "місяць",
    "all": "увесь час",
}

KYIV = ZoneInfo("Europe/Kyiv")
MONTHS_UK = (
    "січ",
    "лют",
    "бер",
    "квіт",
    "трав",
    "черв",
    "лип",
    "серп",
    "вер",
    "жовт",
    "лист",
    "груд",
)
STAGE_LABELS = {"extract": "extract", "rank": "rank", "profile": "profile"}
FUNNEL_LABELS = {
    "start": "старт",
    "profile_submitted": "профіль надіслано",
    "onboarding_completed": "онбординг завершено",
    "first_digest_sent": "перший дайджест",
    "trial_ended": "кінець пробного періоду",
    "payment_succeeded": "оплата",
}


def normalize_window(window: str) -> str:
    return PERIOD_ALIASES.get(window, "all")


def format_kyiv(dt: datetime | None) -> str:
    if dt is None:
        return "немає даних"
    local = dt.astimezone(KYIV)
    month = MONTHS_UK[local.month - 1]
    return f"{local.day} {month} {local.year}, {local:%H:%M}"


def format_relative(dt: datetime | None, *, current: datetime | None = None) -> str:
    if dt is None:
        return "немає даних"
    current = current or now()
    delta = current - dt
    seconds = int(delta.total_seconds())
    if seconds < 60:
        return "щойно"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} хв тому"
    hours = minutes // 60
    if hours < 24:
        return f"{hours} год тому"
    days = hours // 24
    if days < 30:
        return f"{days} дн тому"
    months = days // 30
    if months < 12:
        return f"{months} міс тому"
    years = months // 12
    return f"{years} р тому"


def _since(window: str):
    delta = WINDOWS.get(window, WINDOWS.get(normalize_window(window)))
    return None if delta is None else now() - delta


async def collect_stats(session: AsyncSession, window: str = "all") -> dict:
    current = now()
    since = _since(window)
    users = list(
        (await session.execute(select(User).options(selectinload(User.profile)))).scalars()
    )
    if since is not None:
        new_users = sum(1 for u in users if u.created_at and u.created_at >= since)
        onboarded = sum(1 for u in users if u.onboarded_at and u.onboarded_at >= since)
    else:
        new_users = len(users)
        onboarded = sum(1 for u in users if u.onboarded_at)

    trials = sum(
        1 for u in users if u.subscription_status == TRIAL and u.is_entitled(current)
    )
    free = sum(1 for u in users if u.subscription_status == FREE)
    paid = sum(
        1 for u in users if u.subscription_status == ACTIVE and u.is_entitled(current)
    )
    expired = sum(1 for u in users if u.subscription_status == EXPIRED)
    paused = sum(1 for u in users if u.paused)
    entitled = sum(1 for u in users if u.is_entitled(current))

    match_q = select(func.count(Match.id))
    digest_q = select(func.count(func.distinct(Match.user_id))).where(
        Match.notified_at.is_not(None)
    )
    if since is not None:
        match_q = match_q.where(Match.matched_at >= since)
        digest_q = digest_q.where(Match.notified_at >= since)
    cards = await session.scalar(match_q) or 0
    digests = await session.scalar(digest_q) or 0

    up = await session.scalar(select(func.count(Match.id)).where(Match.feedback == 1)) or 0
    down = (
        await session.scalar(select(func.count(Match.id)).where(Match.feedback == -1)) or 0
    )
    applied = (
        await session.scalar(
            select(func.count(Match.id)).where(Match.applied_at.is_not(None))
        )
        or 0
    )

    spend_q = select(func.coalesce(func.sum(AiUsage.usd), 0))
    if since is not None:
        spend_q = spend_q.where(AiUsage.day >= since.date())
    spend = float(await session.scalar(spend_q) or 0)
    per_user = spend / entitled if entitled else 0.0

    channels = list((await session.execute(select(Channel))).scalars())
    pending_extract = (
        await session.scalar(
            select(func.count(Post.id)).where(~Post.id.in_(select(PostAnalysis.post_id)))
        )
        or 0
    )
    last_collect = max(
        (c.last_collected_at for c in channels if c.last_collected_at), default=None
    )
    avg_rating = await session.scalar(
        select(func.avg(FeedbackForm.rating)).where(FeedbackForm.rating.is_not(None))
    )
    comments = list(
        (
            await session.execute(
                select(FeedbackForm.comment)
                .where(FeedbackForm.comment.is_not(None))
                .order_by(FeedbackForm.answered_at.desc())
                .limit(5)
            )
        ).scalars()
    )
    payments_30 = (
        await session.scalar(
            select(func.coalesce(func.sum(Payment.stars), 0)).where(
                Payment.created_at >= current - timedelta(days=30),
                Payment.is_refunded.is_(False),
            )
        )
        or 0
    )
    spend_by_stage = list(
        (
            await session.execute(
                select(AiUsage.stage, AiUsage.model, func.sum(AiUsage.usd)).group_by(
                    AiUsage.stage, AiUsage.model
                )
            )
        ).all()
    )
    heartbeats = {
        row.job: row for row in (await session.execute(select(WorkerHeartbeat))).scalars()
    }
    events_start = (
        await session.scalar(
            select(func.count(UserEvent.id)).where(UserEvent.event == "start")
        )
        or 0
    )
    return {
        "window": window,
        "new_users": new_users,
        "onboarded": onboarded,
        "trials": trials,
        "free": free,
        "paid": paid,
        "expired": expired,
        "paused": paused,
        "entitled": entitled,
        "digests": digests,
        "cards": cards,
        "feedback_up": up,
        "feedback_down": down,
        "feedback_applied": applied,
        "spend": spend,
        "spend_per_entitled": per_user,
        "channels_total": len(channels),
        "channels_monitored": sum(1 for c in channels if c.status == MONITORED),
        "channels_pending": sum(
            1 for c in channels if c.status in (PENDING_JOIN, PENDING_RESOLVE)
        ),
        "channels_failed": sum(1 for c in channels if c.status == FAILED),
        "last_collect": last_collect,
        "pending_extract": pending_extract,
        "avg_rating": float(avg_rating) if avg_rating is not None else None,
        "comments": [c[:160] for c in comments if c],
        "mrr_stars": int(payments_30),
        "mrr_usd": round(int(payments_30) * 0.009, 4),
        "spend_by_stage": [
            {"stage": s, "model": m, "usd": float(u or 0)} for s, m, u in spend_by_stage
        ],
        "heartbeats": heartbeats,
        "open_batches": await session.scalar(
            select(func.count(ExtractionBatch.id)).where(
                ExtractionBatch.status == "in_progress"
            )
        )
        or 0,
        "events_start": events_start,
    }


def render_stats(data: dict) -> str:
    rating = (
        f"{data['avg_rating']:.2f}" if data.get("avg_rating") is not None else "немає даних"
    )
    comments = (
        "\n".join(f"• {escape_html(c)}" for c in data.get("comments") or [])
        or "немає даних"
    )
    stages = (
        "\n".join(
            f"• {STAGE_LABELS.get(row['stage'], row['stage'])} / "
            f"{escape_html(str(row['model']))}: ${row['usd']:.4f}"
            for row in data.get("spend_by_stage") or []
        )
        or "немає даних"
    )
    last_collect = data.get("last_collect")
    collect_line = (
        f"{format_kyiv(last_collect)} ({format_relative(last_collect)})"
        if last_collect
        else "немає даних"
    )
    stale = ""
    if last_collect is not None and now() - last_collect > timedelta(hours=24):
        collect_line = f"⚠️ {collect_line}"
        stale = "\nЗбір давно не запускався"
    period = PERIOD_LABELS.get(data.get("window"), data.get("window"))
    return (
        f"📊 <b>Статистика</b> · {period}\n\n"
        f"👥 <b>Користувачі</b>\n"
        f"нові: {data['new_users']}\n"
        f"пройшли онбординг: {data['onboarded']}\n"
        f"у пробному періоді: {data['trials']}\n"
        f"безкоштовні: {data['free']}\n"
        f"платні: {data['paid']}\n"
        f"термін закінчився: {data['expired']}\n"
        f"на паузі: {data['paused']}\n\n"
        f"📬 <b>Дайджести</b>\n"
        f"дайджести: {data['digests']}\n"
        f"картки: {data['cards']}\n"
        f"👍 {data['feedback_up']} / 👎 {data['feedback_down']} / "
        f"подали заявку: {data['feedback_applied']}\n"
        f"середня оцінка: {rating}\n\n"
        f"📡 <b>Канали</b>\n"
        f"всього: {data['channels_total']}\n"
        f"під моніторингом: {data['channels_monitored']}\n"
        f"очікують: {data['channels_pending']}\n"
        f"збої: {data['channels_failed']}\n"
        f"останній збір: {collect_line}{stale}\n\n"
        f"💰 <b>Витрати</b>\n"
        f"усього: ${data['spend']:.4f}\n"
        f"на одного користувача з доступом: ${data['spend_per_entitled']:.4f}\n"
        f"{stages}\n\n"
        f"⭐ <b>Дохід</b>\n"
        f"{data['mrr_stars']} Stars ≈ ${data['mrr_usd']}\n\n"
        f"💬 <b>Останні коментарі</b>\n{comments}"
    )


async def funnel_counts(session: AsyncSession) -> dict:
    """Signup funnel from user_events. See M5.3 definitions in the footer."""
    steps = [
        "start",
        "profile_submitted",
        "onboarding_completed",
        "first_digest_sent",
        "trial_ended",
        "payment_succeeded",
    ]
    counts = {}
    for step in steps:
        counts[step] = (
            await session.scalar(
                select(func.count(func.distinct(UserEvent.telegram_id))).where(
                    UserEvent.event == step
                )
            )
            or 0
        )
    conversions = {}
    prev = None
    for step in steps:
        if prev is None:
            conversions[step] = 100.0 if counts[step] else 0.0
        else:
            conversions[step] = (
                round(100.0 * counts[step] / counts[prev], 1) if counts[prev] else 0.0
            )
        prev = step
    return {"counts": counts, "conversions": conversions, "steps": steps}


def render_funnel(data: dict) -> str:
    lines = ["🔽 <b>Воронка</b>"]
    for step in data["steps"]:
        label = FUNNEL_LABELS.get(step, step)
        lines.append(f"{label}: {data['counts'][step]} ({data['conversions'][step]}%)")
    lines.append(
        "Кінець пробного періоду рахується як trial_ended після онбордингу. "
        "Оплата — перший платіж під час пробного періоду або протягом 7 днів після нього."
    )
    return "\n".join(lines)
