"""
Notifier: sends DMs via your own Telegram bot's HTTP API
(https://api.telegram.org/bot<TOKEN>/sendMessage) to your numeric user ID.
"""

from typing import Union

import requests

TELEGRAM_API_BASE = "https://api.telegram.org"
REQUEST_TIMEOUT_SECONDS = 15


def _send_message(bot_token: str, user_id: Union[str, int], text: str) -> bool:
    """
    Low-level sendMessage wrapper. Returns True on success, False on failure
    (never raises -- caller decides how to log/handle).
    """
    url = f"{TELEGRAM_API_BASE}/bot{bot_token}/sendMessage"
    payload = {
        "chat_id": user_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": False,
    }
    try:
        resp = requests.post(url, json=payload, timeout=REQUEST_TIMEOUT_SECONDS)
        if resp.status_code != 200:
            print(f"[notifier] WARNING: sendMessage failed ({resp.status_code}): {resp.text[:300]}")
            return False
        return True
    except requests.RequestException as e:
        print(f"[notifier] WARNING: sendMessage request error: {e}")
        return False


def _escape_html(text: str) -> str:
    return (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


VERDICT_EMOJI = {
    "eligible": "✅",
    "unclear": "❓",
}

INTEREST_EMOJI = {
    "high": "🔥",
    "medium": "",
    "low": "🤍",
}


def format_opportunity_message(
    channel: str,
    message_id: int,
    verdict: str,
    summary_uk: str = "",
    description_uk: str = "",
    age_range: str = "",
    dates: str = "",
    format_location: str = "",
    interest_match: str = "medium",
    reason: str = "",
) -> str:
    """Formats one opportunity as a structured, skimmable Telegram message.

    Layout (each on its own line/paragraph, only shown if it has a value):
        <emoji> <bold summary in Ukrainian>
        🎂 age   📅 dates   📍 format/location

        <description paragraph in Ukrainian>

        <link>

    Falls back to the English `reason` as the headline if `summary_uk` is
    missing (e.g. from a parse-fallback "unclear" verdict), so nothing ever
    renders as an empty message.
    """
    link = f"https://t.me/{channel}/{message_id}"
    verdict_emoji = VERDICT_EMOJI.get(verdict, "❓")
    interest_emoji = INTEREST_EMOJI.get(interest_match, "")

    headline = summary_uk.strip() or reason.strip() or "Можливість (деталі за посиланням)"
    headline_escaped = _escape_html(headline)

    header = f"{verdict_emoji} <b>{headline_escaped}</b>"
    if interest_emoji:
        header = f"{header} {interest_emoji}"

    detail_bits = []
    if age_range.strip():
        detail_bits.append(f"🎂 {_escape_html(age_range.strip())}")
    if dates.strip():
        detail_bits.append(f"📅 {_escape_html(dates.strip())}")
    if format_location.strip():
        detail_bits.append(f"📍 {_escape_html(format_location.strip())}")

    lines = [header]
    if detail_bits:
        lines.append("   ".join(detail_bits))

    description = description_uk.strip()
    if description and description != headline:
        lines.append("")  # blank line before the description paragraph
        lines.append(_escape_html(description))

    lines.append("")  # blank line before the link
    lines.append(f"🔗 <a href=\"{link}\">{_escape_html(channel)}</a>")

    return "\n".join(lines)


def send_opportunity(
    bot_token: str,
    user_id: Union[str, int],
    channel: str,
    message_id: int,
    verdict: str,
    summary_uk: str = "",
    description_uk: str = "",
    age_range: str = "",
    dates: str = "",
    format_location: str = "",
    interest_match: str = "medium",
    reason: str = "",
) -> bool:
    """Sends one formatted opportunity DM. Returns True on success."""
    formatted = format_opportunity_message(
        channel=channel,
        message_id=message_id,
        verdict=verdict,
        summary_uk=summary_uk,
        description_uk=description_uk,
        age_range=age_range,
        dates=dates,
        format_location=format_location,
        interest_match=interest_match,
        reason=reason,
    )
    return _send_message(bot_token, user_id, formatted)


def send_daily_summary(bot_token: str, user_id: Union[str, int], checked: int, forwarded: int) -> bool:
    """Sends the end-of-run summary DM."""
    text = f"opp-filter daily run: checked {checked}, forwarded {forwarded}."
    return _send_message(bot_token, user_id, text)
