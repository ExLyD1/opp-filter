"""Profile analysis retries truncated JSON with a higher token limit."""

from __future__ import annotations

import json
import logging

from oppfilter.profiles import parse_profile
from tests.fakes.llm import FakeAnthropic

GOOD = json.dumps(
    {
        "birth_year": 2006,
        "interest_tags": ["startups"],
        "summary": "student",
        "format_preference": "any",
    }
)
TRUNCATED = '{"birth_year": 2006, "interest_tags": ["start'


async def test_truncated_profile_retries_with_higher_limit(session, monkeypatch, caplog):
    fake = FakeAnthropic()
    fake.queue_script("profile", TRUNCATED, stop_reason="max_tokens")
    fake.queue_script("profile", GOOD, stop_reason="end_turn")
    monkeypatch.setattr("oppfilter.llm.get_client", lambda: fake)

    with caplog.at_level(logging.WARNING):
        data = await parse_profile(session, "студент, цікавлюсь стартапами")

    assert data["interest_tags"] == ["startups"]
    calls = fake.calls_for("profile")
    assert [c.max_tokens for c in calls] == [3000, 6000]
    joined = " ".join(r.getMessage() for r in caplog.records)
    assert "max_tokens" in joined
    assert str(len(TRUNCATED)) in joined
    assert TRUNCATED not in joined
    assert "студент" not in joined


async def test_unparseable_profile_retries_once(session, monkeypatch):
    fake = FakeAnthropic()
    fake.queue_script("profile", "not json at all", stop_reason="end_turn")
    fake.queue_script("profile", GOOD, stop_reason="end_turn")
    monkeypatch.setattr("oppfilter.llm.get_client", lambda: fake)

    data = await parse_profile(session, "опис профілю достатньої довжини")
    assert data["birth_year"] == 2006
    assert [c.max_tokens for c in fake.calls_for("profile")] == [3000, 6000]


async def test_successful_profile_does_not_retry(session, monkeypatch):
    fake = FakeAnthropic()
    fake.set_script("profile", GOOD)
    monkeypatch.setattr("oppfilter.llm.get_client", lambda: fake)

    data = await parse_profile(session, "опис профілю достатньої довжини")
    assert data["summary"] == "student"
    assert [c.max_tokens for c in fake.calls_for("profile")] == [3000]
