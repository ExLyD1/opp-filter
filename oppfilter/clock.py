"""Injectable clock. Tests freeze or advance time by monkeypatching `now`."""

from __future__ import annotations

from datetime import UTC, datetime


def now() -> datetime:
    """Current UTC time. Production code should call this instead of datetime.now."""
    return datetime.now(UTC)
