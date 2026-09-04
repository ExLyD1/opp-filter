"""
Extraction parsing and taxonomy validation.

Both of these are about surviving a model that misbehaves. A malformed batch
response must degrade gracefully rather than lose posts or, worse, silently
attach one post's analysis to another.
"""

from __future__ import annotations

from datetime import date

from oppfilter import taxonomy
from oppfilter.extractor import _parse_chunk
from oppfilter.models import Post, estimate_usd


def _posts(n: int) -> list[Post]:
    return [Post(id=100 + i, channel_id=1, tg_message_id=i, raw_text="x") for i in range(n)]


# ----------------------------------------------------------------------
# Taxonomy
# ----------------------------------------------------------------------


def test_unknown_tags_are_dropped():
    """
    An invented tag can never match anything, so it must not be stored.

    This is the guard on the contract that makes free matching work: both
    sides speak the same fixed vocabulary or the intersection is meaningless.
    """
    assert taxonomy.validate_tags(["startups", "startup_accelerator", "nonsense"]) == [
        "startups"
    ]


def test_tags_are_deduplicated_and_order_preserved():
    assert taxonomy.validate_tags(["hackathon", "startups", "hackathon"]) == [
        "hackathon",
        "startups",
    ]


def test_tags_tolerate_junk_input():
    assert taxonomy.validate_tags(None) == []
    assert taxonomy.validate_tags("startups") == []
    assert taxonomy.validate_tags([1, None, {"a": 1}]) == []


def test_tags_are_case_insensitive():
    assert taxonomy.validate_tags(["Startups", " HACKATHON "]) == [
        "startups",
        "hackathon",
    ]


def test_prompt_block_lists_every_slug():
    """Extraction and profiling must see the identical vocabulary."""
    block = taxonomy.prompt_block()
    for slug in taxonomy.SLUGS:
        assert f"- {slug}:" in block


# ----------------------------------------------------------------------
# Batch response parsing
# ----------------------------------------------------------------------


def test_parses_a_well_formed_response():
    posts = _posts(2)
    raw = (
        '[{"i": 1, "op": false},'
        ' {"i": 2, "op": true, "kind": "Стажування", "title": "Тест",'
        '  "deadline": "2026-09-01", "fmt": "online", "age_min": 16, "age_max": 25,'
        '  "tags": ["startups"], "desc": "Опис", "url": "https://example.com"}]'
    )
    out = _parse_chunk(raw, posts)

    assert len(out) == 2
    assert out[0].is_opportunity is False
    assert out[1].is_opportunity is True
    assert out[1].post_id == posts[1].id
    assert out[1].deadline == date(2026, 9, 1)
    assert out[1].age_min == 16
    assert out[1].topic_tags == ["startups"]


def test_results_are_keyed_by_index_not_position():
    """
    A reordered response must still land on the right posts.

    The model returns "i" per item; trusting list position instead would
    silently attach one post's analysis to another -- a wrong card with a
    wrong link, which is worse than no card.
    """
    posts = _posts(3)
    raw = (
        '[{"i": 3, "op": true, "title": "Третій", "tags": ["startups"], "desc": "c"},'
        ' {"i": 1, "op": true, "title": "Перший", "tags": ["startups"], "desc": "a"},'
        ' {"i": 2, "op": false}]'
    )
    out = _parse_chunk(raw, posts)

    assert out[0].title == "Перший"
    assert out[1].is_opportunity is False
    assert out[2].title == "Третій"
    assert [a.post_id for a in out] == [p.id for p in posts]


def test_missing_items_become_non_opportunities():
    """
    Every post gets a row, always.

    An unaccounted-for post must not stay pending: it would be re-submitted
    and re-charged on every subsequent pass.
    """
    posts = _posts(3)
    out = _parse_chunk('[{"i": 1, "op": false}]', posts)
    assert len(out) == 3
    assert [a.post_id for a in out] == [p.id for p in posts]
    assert all(a.is_opportunity is False for a in out[1:])


def test_unparseable_response_does_not_raise():
    posts = _posts(2)
    out = _parse_chunk("I'm sorry, I can't help with that.", posts)
    assert len(out) == 2
    assert all(a.is_opportunity is False for a in out)


def test_response_wrapped_in_markdown_fences_is_recovered():
    posts = _posts(1)
    raw = '```json\n[{"i": 1, "op": true, "title": "Т", "tags": [], "desc": "d"}]\n```'
    assert _parse_chunk(raw, posts)[0].is_opportunity is True


def test_out_of_range_index_is_ignored():
    posts = _posts(2)
    out = _parse_chunk('[{"i": 99, "op": true, "title": "X"}]', posts)
    assert all(a.is_opportunity is False for a in out)


def test_implausible_ages_are_discarded():
    """A hallucinated age would silently hide this from eligible people."""
    posts = _posts(1)
    raw = '[{"i": 1, "op": true, "title": "T", "age_min": 0, "age_max": 999, "desc": "d"}]'
    analysis = _parse_chunk(raw, posts)[0]
    assert analysis.age_min is None
    assert analysis.age_max is None


def test_malformed_dates_become_null():
    posts = _posts(1)
    raw = '[{"i": 1, "op": true, "title": "T", "deadline": "незабаром", "desc": "d"}]'
    assert _parse_chunk(raw, posts)[0].deadline is None


def test_invalid_format_becomes_null():
    posts = _posts(1)
    raw = '[{"i": 1, "op": true, "title": "T", "fmt": "телепортація", "desc": "d"}]'
    assert _parse_chunk(raw, posts)[0].format is None


# ----------------------------------------------------------------------
# Cost accounting
# ----------------------------------------------------------------------


def test_batch_api_is_half_price():
    full = estimate_usd("claude-haiku-4-5", 1_000_000, 0)
    assert full == 1.00
    assert estimate_usd("claude-haiku-4-5", 1_000_000, 0, batch=True) == 0.50


def test_cached_input_is_discounted():
    """Cache reads bill at roughly a tenth of the input rate."""
    assert estimate_usd("claude-haiku-4-5", 0, 0, cache_read_tokens=1_000_000) == 0.10


def test_output_tokens_dominate():
    """
    The reason terse rejects matter: output costs 5x input on Haiku.

    41% of real traffic is a reject, so shrinking those responses from ~250
    tokens to ~15 is the single cheapest win in the pipeline.
    """
    full_extraction = estimate_usd("claude-haiku-4-5", 400, 250)
    terse_reject = estimate_usd("claude-haiku-4-5", 400, 15)
    assert terse_reject < full_extraction / 2


# ----------------------------------------------------------------------
# Truncated responses (max_tokens hit mid-array)
# ----------------------------------------------------------------------


def test_truncated_response_salvages_complete_items():
    """
    Regression: one truncated chunk lost all 25 of its posts.

    A response cut off by max_tokens has no closing bracket, so strict parsing
    discarded the whole chunk over its last half-written item. The finished
    items must survive.
    """
    posts = _posts(3)
    raw = (
        '```json\n[\n  {"i": 1, "op": false},\n'
        '  {"i": 2, "op": true, "title": "Хакатон", "tags": ["hackathon"], "desc": "d"},\n'
        '  {"i": 3, "op": true, "title": "Обрі'
    )
    out = _parse_chunk(raw, posts)

    assert out[0].is_opportunity is False
    assert out[1].is_opportunity is True
    assert out[1].title == "Хакатон"
    # The genuinely truncated item is the only casualty.
    assert out[2].is_opportunity is False


def test_salvage_is_not_confused_by_braces_inside_strings():
    """A description containing braces must not desynchronise depth counting."""
    from oppfilter.llm import _salvage_objects

    raw = '[{"i": 1, "desc": "cost is {50} per {unit}"}, {"i": 2, "desc": "a \\" quote"}'
    out = _salvage_objects(raw)
    assert len(out) == 2
    assert out[0]["desc"] == "cost is {50} per {unit}"
    assert out[1]["i"] == 2


def test_well_formed_arrays_still_take_the_fast_path():
    from oppfilter.llm import parse_json_array

    assert parse_json_array('[{"a": 1}, {"b": 2}]') == [{"a": 1}, {"b": 2}]
    assert parse_json_array("not json at all") is None
