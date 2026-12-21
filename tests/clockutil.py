"""Freeze or advance the product clock across modules that imported `now`."""

from __future__ import annotations

from datetime import datetime

MODULES = (
    "oppfilter.clock",
    "oppfilter.digest",
    "oppfilter.checkins",
    "oppfilter.feedback",
    "oppfilter.analytics",
    "oppfilter.matcher",
    "oppfilter.bot.billing",
    "oppfilter.bot.onboarding",
    "oppfilter.bot.menu",
    "oppfilter.bot.channels",
    "oppfilter.bot.admin",
    "oppfilter.alerts",
    "oppfilter.notify_admin",
    "oppfilter.llm",
    "oppfilter.collector",
    "oppfilter.admin_stats",
    "oppfilter.bot.common",
)


def freeze_clock(monkeypatch, moment: datetime) -> None:
    def _now() -> datetime:
        return moment

    for name in MODULES:
        try:
            module = __import__(name, fromlist=["now"])
        except ImportError:
            continue
        if hasattr(module, "now"):
            monkeypatch.setattr(module, "now", _now)
        if hasattr(module, "clock_now"):
            monkeypatch.setattr(module, "clock_now", _now)
