"""
Anthropic pricing, kept separate from the schema it feeds.

Verified 2026-12-21 against:
https://docs.anthropic.com/en/docs/about-claude/pricing
https://docs.anthropic.com/en/docs/about-claude/models

Unknown model ids fail safe: the most expensive known rates are used so the
daily budget cannot under-trigger.
"""

from __future__ import annotations

import logging

log = logging.getLogger(__name__)

# USD per million tokens. Cache-read uses CACHE_READ_DISCOUNT of the input rate.
PRICING_USD_PER_MTOK = {
    # Project default until H3.
    "claude-haiku-4-5": {"in": 1.00, "out": 5.00},
    "claude-haiku-4-5-20251001": {"in": 1.00, "out": 5.00},
    # Current Sonnet ids the owner may select.
    "claude-sonnet-5": {"in": 2.00, "out": 10.00},
    "claude-sonnet-5-5": {"in": 2.00, "out": 10.00},
    # Upper-bound Opus ids.
    "claude-opus-5": {"in": 5.00, "out": 25.00},
    "claude-opus-5-5": {"in": 4.00, "out": 20.00},
    # Newer cheap Haiku, recorded so a future switch is not "unknown".
    "claude-haiku-5-5": {"in": 0.10, "out": 0.50},
    # Highest published rates on the pricing page (fail-safe ceiling).
    "claude-fable-5-1": {"in": 10.00, "out": 50.00},
    "claude-mythos-5-1": {"in": 10.00, "out": 50.00},
}

CACHE_READ_DISCOUNT = 0.1  # cached input tokens bill at ~10% of the input rate
CACHE_WRITE_PREMIUM = 1.25  # writing a new cache entry costs 25% more than input

_unknown_logged: set[str] = set()


def most_expensive_rates() -> dict[str, float]:
    return max(PRICING_USD_PER_MTOK.values(), key=lambda r: (r["out"], r["in"]))


def rates_for(model: str) -> dict[str, float]:
    rates = PRICING_USD_PER_MTOK.get(model)
    if rates is not None:
        return rates
    if model not in _unknown_logged:
        log.error(
            "unknown Anthropic model id %r -- using most expensive known rates",
            model,
        )
        _unknown_logged.add(model)
    return most_expensive_rates()


def require_known_model(model: str) -> None:
    if model not in PRICING_USD_PER_MTOK:
        raise RuntimeError(
            f"MODEL {model!r} is not in the pricing table; refusing to start"
        )


def estimate_usd(
    model: str,
    tokens_in: int,
    tokens_out: int,
    cache_read_tokens: int = 0,
    cache_creation_tokens: int = 0,
    batch: bool = False,
) -> float:
    """Dollar cost of one call. Unknown models use the most expensive known rates."""
    rates = rates_for(model)
    usd = (
        tokens_in * rates["in"]
        + cache_read_tokens * rates["in"] * CACHE_READ_DISCOUNT
        + cache_creation_tokens * rates["in"] * CACHE_WRITE_PREMIUM
        + tokens_out * rates["out"]
    ) / 1_000_000
    return usd * 0.5 if batch else usd
