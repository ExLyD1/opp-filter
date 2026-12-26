"""Validate production env without printing values."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

REQUIRED_BOTH = [
    "DATABASE_URL",
    "BOT_TOKEN",
    "ANTHROPIC_API_KEY",
    "ADMIN_IDS",
    "MODEL",
]
REQUIRED_WORKER = ["TG_API_ID", "TG_API_HASH"]


def _load_example(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        out[key.strip()] = value.strip()
    return out


def check(env: dict[str, str], *, worker: bool = False) -> list[tuple[str, bool]]:
    keys = list(REQUIRED_BOTH)
    if worker:
        keys.extend(REQUIRED_WORKER)
    return [(key, bool(env.get(key))) for key in keys]


def check_example(path: Path) -> list[tuple[str, bool]]:
    example = _load_example(path)
    # Empty secret values are allowed in the example; the keys must exist.
    keys = [*REQUIRED_BOTH, "TG_API_ID", "TG_API_HASH", "TRIAL_DAYS"]
    return [(key, key in example) for key in keys]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--example", default=None)
    parser.add_argument("--worker", action="store_true")
    args = parser.parse_args(argv)
    if args.example:
        rows = check_example(Path(args.example))
    else:
        rows = check(dict(os.environ), worker=args.worker)
    failed = False
    for key, ok in rows:
        print(f"{'PASS' if ok else 'FAIL'} {key}")
        failed = failed or not ok
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
