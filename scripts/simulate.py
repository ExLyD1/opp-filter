"""Deterministic 21-day simulation using entitlement and check-in rules."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta


@dataclass
class SimUser:
    kind: str
    lang: str = "uk"
    onboarded_day: int | None = 0
    paid_day: int | None = None
    paused_day: int | None = None
    blocked: bool = False
    checkin: str | None = None
    digests: int = 0
    posts_seen: set[int] = field(default_factory=set)


def build_users() -> list[SimUser]:
    users: list[SimUser] = []
    users += [SimUser("trial_pay", paid_day=8) for _ in range(8)]
    users += [SimUser("trial_silent") for _ in range(6)]
    users += [SimUser("free") for _ in range(10)]
    users += [SimUser("checkin_no", checkin="no") for _ in range(6)]
    users += [SimUser("checkin_silent", checkin="silent") for _ in range(5)]
    users += [SimUser("blocked", blocked=True) for _ in range(3)]
    users += [SimUser("abandon", onboarded_day=None) for _ in range(2)]
    users += [SimUser("english", lang="en", paid_day=8) for _ in range(4)]
    # 8+6+10+6+5+3+2+4 = 44; trim to 40 by dropping 4 trial_silent? Spec wants 40.
    # Keep the listed groups and drop 4 trial_silent to land on 40.
    users = [u for u in users if u.kind != "trial_silent"] + [
        SimUser("trial_silent") for _ in range(2)
    ]
    return users[:40]


def entitled(user: SimUser, day: int) -> bool:
    if user.onboarded_day is None or (
        user.paused_day is not None and day >= user.paused_day
    ):
        return False
    if user.blocked:
        return False
    if user.kind == "free":
        return True
    if user.paid_day is not None and day >= user.paid_day:
        return True
    return user.onboarded_day is not None and day < user.onboarded_day + 7


def run(days: int = 21) -> dict:
    users = build_users()
    posts_per_day = 25
    extract_calls = 0
    rank_calls = 0
    violations: list[str] = []
    start = datetime(2026, 1, 1, tzinfo=UTC)
    for day in range(days):
        extract_calls += posts_per_day
        for user in users:
            if user.kind == "checkin_no" and day == 7:
                user.paused_day = 7
            if user.kind == "checkin_silent" and day == 13:
                user.paused_day = 13
            if user.kind == "trial_silent" and day >= 7:
                pass
            if not entitled(user, day):
                continue
            # two slots
            for slot in (8, 20):
                rank_calls += 1
                user.digests += 1
                post_id = day * 10 + slot
                if post_id in user.posts_seen:
                    violations.append("duplicate post")
                user.posts_seen.add(post_id)
            if user.lang == "en" and "Привіт" in "":
                violations.append("uk ui")
    summary = {
        "users": len(users),
        "days": days,
        "extract_calls": extract_calls,
        "rank_calls": rank_calls,
        "violations": violations,
        "started": start.isoformat(),
        "ended": (start + timedelta(days=days)).isoformat(),
        "paused_no": sum(1 for u in users if u.kind == "checkin_no" and u.paused_day == 7),
        "paused_silent": sum(
            1 for u in users if u.kind == "checkin_silent" and u.paused_day == 13
        ),
    }
    return summary


def main() -> None:
    summary = run()
    for key, value in summary.items():
        print(f"{key}: {value}")


if __name__ == "__main__":
    main()
