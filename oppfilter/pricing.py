"""
Anthropic pricing, kept separate from the schema it feeds.

Verify against platform.claude.com/docs/en/about-claude/pricing -- these move.
"""

from __future__ import annotations

PRICING_USD_PER_MTOK = {
    "claude-haiku-4-5": {"in": 1.00, "out": 5.00},
    "claude-sonnet-5": {"in": 2.00, "out": 10.00},
    "claude-opus-5": {"in": 5.00, "out": 25.00},
}

CACHE_READ_DISCOUNT = 0.1  # cached input tokens bill at ~10% of the input rate
CACHE_WRITE_PREMIUM = 1.25  # writing a new cache entry costs 25% more than input


def estimate_usd(
    model: str,
    tokens_in: int,
    tokens_out: int,
    cache_read_tokens: int = 0,
    cache_creation_tokens: int = 0,
    batch: bool = False,
) -> float:
    """Dollar cost of one call. Falls back to Haiku rates for unknown models."""
    rates = PRICING_USD_PER_MTOK.get(model, PRICING_USD_PER_MTOK["claude-haiku-4-5"])
    usd = (
        tokens_in * rates["in"]
        + cache_read_tokens * rates["in"] * CACHE_READ_DISCOUNT
        + cache_creation_tokens * rates["in"] * CACHE_WRITE_PREMIUM
        + tokens_out * rates["out"]
    ) / 1_000_000
    return usd * 0.5 if batch else usd
