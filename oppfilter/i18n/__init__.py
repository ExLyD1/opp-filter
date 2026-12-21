"""Translation helper. Missing keys fall back to Ukrainian and log a warning."""

from __future__ import annotations

import logging

from oppfilter.config import get_settings
from oppfilter.i18n import en, uk

log = logging.getLogger(__name__)

CATALOGS = {"uk": uk.STRINGS, "en": en.STRINGS}


def normalize_lang(raw: str | None) -> str:
    if not raw:
        return get_settings().default_lang
    low = raw.lower()
    if low.startswith("en"):
        return "en"
    if low.startswith("uk") or low.startswith("ru"):
        return "uk"
    return get_settings().default_lang


def t(key: str, lang: str | None = None, **kwargs) -> str:
    lang = normalize_lang(lang)
    catalog = CATALOGS.get(lang) or CATALOGS["uk"]
    text = catalog.get(key)
    if text is None:
        log.warning("missing i18n key %s in %s", key, lang)
        text = CATALOGS["uk"].get(key, key)
    if kwargs:
        try:
            return text.format(**kwargs)
        except Exception:
            return text
    return text
