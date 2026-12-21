"""Catalog parity and language helpers."""

from __future__ import annotations

import re

from oppfilter.i18n import en, normalize_lang, t, uk

CYR = re.compile(r"[А-Яа-яЇїІіЄєҐґ]")
PLACEHOLDER = re.compile(r"\{([a-z_]+)\}")
ALLOWED_EN_CYR = ("Можливості", "Українська")


def test_key_sets_identical():
    assert set(uk.STRINGS) == set(en.STRINGS)


def test_placeholders_identical():
    for key in uk.STRINGS:
        assert set(PLACEHOLDER.findall(uk.STRINGS[key])) == set(
            PLACEHOLDER.findall(en.STRINGS[key])
        )


def test_english_has_no_cyrillic_except_whitelist():
    for key, value in en.STRINGS.items():
        stripped = value
        for noun in ALLOWED_EN_CYR:
            stripped = stripped.replace(noun, "")
        assert not CYR.search(stripped), key


def test_html_balanced():
    tag = re.compile(r"</?([a-z]+)>")
    for catalog in (uk.STRINGS, en.STRINGS):
        for key, value in catalog.items():
            stack = []
            for m in tag.finditer(value):
                raw = m.group(0)
                name = m.group(1)
                if raw.startswith("</"):
                    assert stack and stack[-1] == name, key
                    stack.pop()
                else:
                    stack.append(name)
            assert stack == [], key


def test_fallback_and_normalize():
    assert normalize_lang("en-US") == "en"
    assert normalize_lang("uk-UA") == "uk"
    assert normalize_lang("ru") == "uk"
    assert "Hi" in t("WELCOME", "en")
    assert "Привіт" in t("WELCOME", "uk")
