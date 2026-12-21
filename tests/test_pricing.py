"""Pricing fail-safe: unknown models must not silently use Haiku rates."""

from __future__ import annotations

import pytest

from oppfilter.pricing import estimate_usd, require_known_model


def test_known_haiku_input_rate():
    assert estimate_usd("claude-haiku-4-5", 1_000_000, 0) == 1.00


def test_batch_discount():
    assert estimate_usd("claude-haiku-4-5", 1_000_000, 0, batch=True) == 0.50


def test_cache_read_and_write_math():
    assert estimate_usd("claude-haiku-4-5", 0, 0, cache_read_tokens=1_000_000) == 0.10
    assert estimate_usd("claude-haiku-4-5", 0, 0, cache_creation_tokens=1_000_000) == 1.25


def test_unknown_model_uses_expensive_fallback(caplog):
    cheap = estimate_usd("claude-haiku-4-5", 1_000_000, 1_000_000)
    unknown = estimate_usd("claude-not-a-real-model", 1_000_000, 1_000_000)
    assert unknown > cheap
    assert unknown == estimate_usd("claude-fable-5-1", 1_000_000, 1_000_000)
    assert any("unknown Anthropic model" in r.message for r in caplog.records)


def test_startup_refuses_unknown_model():
    with pytest.raises(RuntimeError, match="pricing table"):
        require_known_model("nope")
    require_known_model("claude-haiku-4-5")
