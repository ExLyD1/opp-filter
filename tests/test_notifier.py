"""
Card rendering.

Everything in a card is untrusted text: post bodies are written by channel
owners and the "why" line derives from user-supplied profiles. Telegram's HTML
parse mode means an unescaped `<` is at best a broken message and at worst
injected markup.
"""

from __future__ import annotations

from datetime import date

from oppfilter.models import Channel, Post, PostAnalysis
from oppfilter.notifier import digest_header, escape_html, render_card


def _analysis(**kw) -> PostAnalysis:
    defaults = {
        "post_id": 1,
        "is_opportunity": True,
        "title": "Онлайн-стажування бізнес-асистента",
        "kind": "Стажування",
        "age_min": 16,
        "age_max": 25,
        "deadline": date(2026, 9, 1),
        "format": "online",
        "description_uk": "Стажування для тих, хто хоче спробувати себе в бізнесі.",
        "model": "test",
        "topic_tags": ["startups"],
    }
    defaults.update(kw)
    return PostAnalysis(**defaults)


def test_renders_all_fields():
    card = render_card(_analysis(), why="збігається з інтересом до бізнесу")
    assert "🎯" in card
    assert "Онлайн-стажування бізнес-асистента" in card
    assert "🎂 16-25" in card
    assert "📅 до 01.09" in card
    assert "🟢 онлайн" in card
    assert "💡" in card


def test_missing_fields_are_simply_omitted():
    """A sparse analysis must still render a sane card, not empty labels."""
    card = render_card(
        _analysis(
            kind=None,
            age_min=None,
            age_max=None,
            deadline=None,
            format=None,
            description_uk=None,
        )
    )
    assert "🎂" not in card
    assert "📅" not in card
    assert "🌍" not in card
    assert "Онлайн-стажування" in card


def test_open_ended_age_renders_as_plus():
    assert "🎂 18+" in render_card(_analysis(age_min=18, age_max=None))


def test_untitled_analysis_still_renders():
    assert "Можливість" in render_card(_analysis(title=None))


def test_html_in_post_text_is_escaped():
    """
    A post containing markup must not break or inject into the message.

    Channel owners write this text; it is not ours to trust.
    """
    card = render_card(
        _analysis(
            title="<b>Хакатон</b> & друзі",
            description_uk="<script>alert(1)</script>",
        )
    )
    assert "&lt;b&gt;" in card
    assert "&lt;script&gt;" in card
    assert "<script>" not in card
    assert "&amp;" in card


def test_why_line_is_escaped():
    """The why line derives from the user's own free-text profile."""
    card = render_card(_analysis(), why="<img src=x>")
    assert "&lt;img" in card
    assert "<img" not in card


def test_escape_handles_all_three_characters():
    assert escape_html("<a & b>") == "&lt;a &amp; b&gt;"


def test_ampersand_escaped_before_brackets():
    """Escaping & last would double-escape the entities we just created."""
    assert escape_html("<") == "&lt;"
    assert "&amp;lt;" not in escape_html("<")


def test_digest_header_pluralises_ukrainian():
    assert "1 можливість" in digest_header(1)
    assert "3 можливості" in digest_header(3)
    assert "5 можливостей" in digest_header(5)
    # 11-14 take the genitive plural despite ending in 1-4.
    assert "11 можливостей" in digest_header(11)
    assert "12 можливостей" in digest_header(12)
    assert "22 можливості" in digest_header(22)
