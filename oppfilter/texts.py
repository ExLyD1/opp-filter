"""User-facing copy. Strings live in i18n catalogs; this module keeps the old API."""

from __future__ import annotations

from datetime import date

from oppfilter.config import get_settings
from oppfilter.escaping import escape_html
from oppfilter.i18n import t

_s = get_settings()


def _u(key: str, **kwargs) -> str:
    return t(key, "uk", **kwargs)


WELCOME = _u("WELCOME")
ASK_ABOUT = _u("ASK_ABOUT")
PROFILE_THINKING = _u("PROFILE_THINKING")
CV_THINKING = _u("CV_THINKING")
PROFILE_FAILED = _u("PROFILE_FAILED")
CV_NOT_PDF = _u("CV_NOT_PDF")
CV_TOO_BIG = _u("CV_TOO_BIG")
CV_UNREADABLE = _u("CV_UNREADABLE")
CV_UPDATED = _u("CV_UPDATED")
ASK_BIRTH_YEAR = _u("ASK_BIRTH_YEAR")
BAD_BIRTH_YEAR = _u("BAD_BIRTH_YEAR")
MENU_TITLE = _u("MENU_TITLE")
BTN_PROFILE = _u("BTN_PROFILE")
BTN_CHANNELS = _u("BTN_CHANNELS")
BTN_SETTINGS = _u("BTN_SETTINGS")
BTN_BACKFILL = _u("BTN_BACKFILL")
BTN_BILLING = _u("BTN_BILLING")
BTN_HELP = _u("BTN_HELP")
HELP = _u("HELP")
BTN_ADD_CHANNEL = _u("BTN_ADD_CHANNEL")
BTN_ENABLE_PACK = _u("BTN_ENABLE_PACK")
BTN_REMOVE_CHANNEL = _u("BTN_REMOVE_CHANNEL")
ASK_CHANNEL_LINK = _u("ASK_CHANNEL_LINK")
PACK_ALREADY_ON = _u("PACK_ALREADY_ON")
BACKFILL_PICK = _u("BACKFILL_PICK")
BACKFILL_RUNNING = _u("BACKFILL_RUNNING")
BACKFILL_EMPTY = _u("BACKFILL_EMPTY")
BACKFILL_COOLDOWN = _u("BACKFILL_COOLDOWN")
SETTINGS_TITLE = _u("SETTINGS_TITLE")
SETTINGS_PAUSED = _u("SETTINGS_PAUSED")
SETTINGS_ACTIVE = _u("SETTINGS_ACTIVE")
DELETED = _u("DELETED")
PAYWALL = _u("PAYWALL")
INVOICE_TITLE_MONTH = _u("INVOICE_TITLE_MONTH")
INVOICE_DESC = _u("INVOICE_DESC")
PAYSUPPORT = _u("PAYSUPPORT")
NOT_ENTITLED = _u("NOT_ENTITLED")


def profile_summary(
    birth_year: int | None,
    city: str | None,
    tags: list[str],
    birth_date: date | None = None,
    lang: str = "uk",
) -> str:
    from oppfilter.taxonomy import label

    lines = [t("PROFILE_SUMMARY_HEAD", lang), ""]
    if birth_date:
        lines.append(t("PROFILE_BIRTH_DATE", lang, date=birth_date.strftime("%d.%m.%Y")))
    elif birth_year:
        lines.append(t("PROFILE_BIRTH_YEAR", lang, year=birth_year))
    if city:
        lines.append(t("PROFILE_CITY", lang, city=escape_html(city)))
    if tags:
        lines.append(t("PROFILE_TAGS", lang, tags=", ".join(label(x) for x in tags)))
    lines.append("")
    lines.append(t("PROFILE_EDIT_HINT", lang))
    return "\n".join(lines)


def pack_activated(count: int, lang: str = "uk") -> str:
    return t("PACK_ACTIVATED", lang, count=count)


def trial_notice(days: int, lang: str = "uk", hours: str = "8,20") -> str:
    return t("TRIAL_NOTICE", lang, days=days, hours=hours)


def channels_list(
    names: list[str], pack_count: int, own_count: int, lang: str = "uk"
) -> str:
    if not names:
        return t("CHANNELS_EMPTY", lang)
    listed = "\n".join(f"• {escape_html(n)}" for n in names[:30])
    more = f"\n…+{len(names) - 30}" if len(names) > 30 else ""
    return f"{t('CHANNELS_HEAD', lang, count=len(names))}\n\n{listed}{more}"


def profile_detail(profile, lang: str = "uk") -> str:
    from oppfilter.taxonomy import label

    p = profile
    lines = [t("BTN_PROFILE", lang), ""]
    if p.birth_date:
        lines.append(t("PROFILE_BIRTH_DATE", lang, date=p.birth_date.strftime("%d.%m.%Y")))
    elif p.birth_year:
        lines.append(t("PROFILE_BIRTH_YEAR", lang, year=p.birth_year))
    if p.city:
        lines.append(t("PROFILE_CITY", lang, city=escape_html(p.city)))
    if p.interest_tags:
        lines.append(
            t("PROFILE_TAGS", lang, tags=", ".join(label(x) for x in p.interest_tags))
        )
    if p.cv_summary:
        lines += ["", f"<i>{escape_html(p.cv_summary)}</i>"]
    elif p.raw_bio:
        lines += ["", escape_html(p.raw_bio)]
    return "\n".join(lines)


def channels_added(
    added: list[str],
    pending: list[str],
    already: list[str],
    failed: list[str],
    lang: str = "uk",
) -> str:
    lines = []
    if added:
        lines.append("✅\n" + "\n".join(f"• {escape_html(c)}" for c in added))
    if pending:
        lines.append("⏳\n" + "\n".join(f"• {escape_html(c)}" for c in pending))
    if already:
        lines.append("ℹ️\n" + "\n".join(f"• {escape_html(c)}" for c in already))
    if failed:
        lines.append("❌\n" + "\n".join(f"• {escape_html(c)}" for c in failed))
    return "\n\n".join(lines) or t("CHANNELS_NONE_FOUND", lang)


def channel_removed(name: str, lang: str = "uk") -> str:
    return t("CHANNEL_REMOVED", lang, name=escape_html(name))


def billing_offer(status: str, until: str | None, lang: str = "uk") -> str:
    if status == "trial":
        head = t("BILLING_TRIAL", lang, until=until or "")
    elif status == "active":
        head = t("BILLING_ACTIVE", lang, until=until or "")
    elif status == "expired":
        head = t("BILLING_EXPIRED", lang)
    else:
        head = t("BTN_BILLING", lang)
    return f"{head}\n\n{t('BILLING_PLAN', lang, stars=_s.price_stars_monthly)}"


def payment_ok(until: str, lang: str = "uk") -> str:
    return t("PAYMENT_OK", lang, until=until)
