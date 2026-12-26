"""User-facing copy. Strings live in i18n catalogs; this module keeps the old API."""

from __future__ import annotations

from datetime import date

from oppfilter.config import get_settings
from oppfilter.escaping import escape_html
from oppfilter.i18n import t

_s = get_settings()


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
        lines.append(t("PROFILE_TAGS", lang, tags=", ".join(label(x, lang) for x in tags)))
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
            t(
                "PROFILE_TAGS",
                lang,
                tags=", ".join(label(x, lang) for x in p.interest_tags),
            )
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
