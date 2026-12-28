"""
Delivery: render matches as cards and send them via the Bot API.

Sending goes through the bot, never the monitoring account -- the Bot API is
free, rate-limited politely, and entirely within Telegram's terms. The MTProto
session reads and nothing else.

Rate limits: roughly 30 messages/second globally but only about one per second
to a single chat. A digest is several messages to one chat, which is exactly
the shape that trips the per-chat limit, so sends are paced and 429s honour
`retry_after`.
"""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot
from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from sqlalchemy.ext.asyncio import AsyncSession

from oppfilter.clock import now as clock_now
from oppfilter.escaping import escape_html
from oppfilter.i18n import t
from oppfilter.models import Channel, Match, Post, PostAnalysis, User
from oppfilter.ranker import Ranked

log = logging.getLogger(__name__)

SECONDS_BETWEEN_MESSAGES = 1.1  # just over the ~1 msg/s per-chat limit

FORMAT_EMOJI = {"online": "🟢", "offline": "🟠", "hybrid": "🔵"}
FORMAT_KEYS = {
    "online": "CARD_FMT_ONLINE",
    "offline": "CARD_FMT_OFFLINE",
    "hybrid": "CARD_FMT_HYBRID",
}


def render_card(analysis: PostAnalysis, why: str | None = None, lang: str = "uk") -> str:
    """One opportunity, as a compact scannable card."""
    title = analysis.title or t("CARD_FALLBACK_TITLE", lang)
    lines = [f"🎯 <b>{escape_html(title)}</b>"]

    facts: list[str] = []
    if analysis.kind:
        facts.append(f"🏫 {escape_html(analysis.kind)}")
    if analysis.age_min or analysis.age_max:
        lo = analysis.age_min or ""
        hi = analysis.age_max or ""
        facts.append(f"🎂 {lo}-{hi}" if lo and hi else f"🎂 {lo or hi}+")
    if analysis.deadline:
        facts.append(t("CARD_DEADLINE", lang, date=analysis.deadline.strftime("%d.%m")))
    elif analysis.starts_at:
        facts.append(t("CARD_STARTS", lang, date=analysis.starts_at.strftime("%d.%m")))
    if analysis.format in FORMAT_EMOJI:
        location = f", {analysis.location}" if analysis.location else ""
        label = t(FORMAT_KEYS[analysis.format], lang)
        facts.append(f"🌍 {FORMAT_EMOJI[analysis.format]} {label}{escape_html(location)}")
    elif analysis.location:
        facts.append(f"🌍 {escape_html(analysis.location)}")
    if facts:
        lines.append("   ".join(facts))

    if analysis.eligibility_notes:
        lines.append(f"✅ {escape_html(analysis.eligibility_notes)}")

    description = analysis.description_uk
    note = None
    if lang == "en":
        if analysis.description_en:
            description = analysis.description_en
        elif analysis.description_uk:
            description = analysis.description_uk
            note = t("CARD_TRANSLATE_NOTE", lang)
    if description:
        lines.append("")
        lines.append(escape_html(description))
        if note:
            lines.append(escape_html(note))

    if why:
        lines.append("")
        lines.append(f"💡 <i>{escape_html(why)}</i>")

    return "\n".join(lines)


def card_keyboard(
    post: Post, analysis: PostAnalysis, channel: Channel, lang: str = "uk"
) -> InlineKeyboardMarkup:
    """Source + apply links, and the feedback buttons V2 will learn from."""
    link_row = [
        InlineKeyboardButton(
            text=t("CARD_ORIGINAL", lang),
            url=f"https://t.me/{channel.tg_handle}/{post.tg_message_id}",
        )
    ]
    if analysis.apply_url and analysis.apply_url.startswith(("http://", "https://")):
        link_row.append(
            InlineKeyboardButton(text=t("CARD_APPLY", lang), url=analysis.apply_url)
        )

    return InlineKeyboardMarkup(
        inline_keyboard=[
            link_row,
            [
                InlineKeyboardButton(
                    text=t("FB_UP", lang), callback_data=f"fb:{post.id}:up"
                ),
                InlineKeyboardButton(
                    text=t("FB_DOWN", lang), callback_data=f"fb:{post.id}:down"
                ),
                InlineKeyboardButton(
                    text=t("FB_APPLIED", lang), callback_data=f"fb:{post.id}:applied"
                ),
            ],
        ]
    )


def digest_header(count: int, hour: int | None = None, lang: str = "uk") -> str:
    """
    The digest greeting, matched to the slot it is sent in.

    With three slots a fixed "доброго ранку" would be wrong twice a day.
    """
    if hour is None or 5 <= hour < 12:
        greeting = t("DIGEST_MORNING", lang)
    elif 12 <= hour < 17:
        greeting = t("DIGEST_DAY", lang)
    else:
        greeting = t("DIGEST_EVENING", lang)

    if lang != "uk":
        if count == 1:
            return t("DIGEST_FOUND_ONE", lang, greeting=greeting)
        return t("DIGEST_FOUND_MANY", lang, greeting=greeting, count=count)
    if count == 1:
        return f"{greeting} Знайшов <b>1 можливість</b> для тебе 👇"
    word = (
        "можливості"
        if 2 <= count % 10 <= 4 and not 12 <= count % 100 <= 14
        else "можливостей"
    )
    return f"{greeting} Знайшов <b>{count} {word}</b> для тебе 👇"


async def _send(bot: Bot, chat_id: int, text: str, **kwargs) -> bool:
    """
    Send one message, honouring flood control. Returns False if undeliverable.

    A TelegramRetryAfter is Telegram telling us exactly how long to wait; we
    wait that long and try once more rather than hammering.
    """
    for attempt in range(2):
        try:
            await bot.send_message(
                chat_id, text, parse_mode="HTML", disable_web_page_preview=True, **kwargs
            )
            return True
        except TelegramRetryAfter as e:
            log.warning("flood control: sleeping %ss", e.retry_after)
            await asyncio.sleep(e.retry_after + 1)
        except TelegramForbiddenError:
            # User blocked the bot or deleted their account. Not retryable.
            log.info("chat %s unreachable (blocked/deleted)", chat_id)
            return False
        except Exception:
            log.exception("send failed for chat %s (attempt %d)", chat_id, attempt + 1)
            await asyncio.sleep(1)
    return False


async def send_digest(
    bot: Bot,
    session: AsyncSession,
    user: User,
    ranked: list[Ranked],
    local_hour: int | None = None,
) -> int:
    """
    Send one user's digest and record the matches. Returns cards delivered.

    A Match row is written for every item we attempted, delivered or not: its
    UNIQUE(user_id, post_id) is what guarantees the same opportunity is never
    sent twice, including across on-demand backfills.
    """
    if not ranked:
        return 0

    current = clock_now()
    lang = user.lang or "uk"
    if not await _send(bot, user.telegram_id, digest_header(len(ranked), local_hour, lang)):
        user.paused = True
        user.pause_reason = "inactive"
        user.bot_blocked = True
        from oppfilter.analytics import track_error
        from oppfilter.notify_admin import notify_admins

        await track_error(session, user, "bot_blocked")

        await notify_admins(
            bot,
            f"User {user.telegram_id} blocked the bot; paused",
            dedup_key=f"blocked:{user.id}",
        )
        return 0

    sent = 0
    for (post, analysis, channel), why in ranked:
        await asyncio.sleep(SECONDS_BETWEEN_MESSAGES)
        ok = await _send(
            bot,
            user.telegram_id,
            render_card(analysis, why, lang),
            reply_markup=card_keyboard(post, analysis, channel, lang),
        )
        session.add(
            Match(
                user_id=user.id,
                post_id=post.id,
                rank_reason=why,
                notified_at=current if ok else None,
            )
        )
        sent += int(ok)

    log.info("digest: user=%s sent=%d/%d", user.telegram_id, sent, len(ranked))
    return sent
