"""
Seed the shared "Можливості" pack and the active taxonomy.

Carries over the prototype's channel list and, crucially, its state.json
cursors -- so the first collection pass picks up where the daily script left
off instead of re-reading (and re-paying to analyse) months of backlog.

Idempotent: safe to re-run after adding handles to prototype/channels.py.

    docker compose run --rm worker python -m scripts.seed
"""

from __future__ import annotations

import asyncio
import json
from pathlib import Path

from sqlalchemy import select

from oppfilter import taxonomy
from oppfilter.db import session_scope
from oppfilter.models import MONITORED, MTPROTO, Channel, Taxonomy

ROOT = Path(__file__).resolve().parent.parent


def load_handles_from_text(path: Path) -> list[str]:
    """Load handles from a plain text file: comments, blanks, @, t.me/, duplicates."""
    seen: set[str] = set()
    handles: list[str] = []
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        line = line.removeprefix("https://").removeprefix("http://")
        line = line.removeprefix("t.me/").removeprefix("telegram.me/")
        line = line.lstrip("@").strip().strip("/")
        if not line or line in seen:
            continue
        seen.add(line)
        handles.append(line)
    return handles


def _prototype_channels() -> list[str]:
    """Channel handles from prototype/channels.py, if it is still there."""
    try:
        from prototype.channels import CHANNELS

        return list(CHANNELS)
    except ImportError:
        print("! prototype/channels.py not found -- seeding taxonomy only")
        return []


def _prototype_cursors() -> dict[str, int]:
    """last-seen message ids from the prototype's state.json."""
    path = ROOT / "state.json"
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return {}


async def seed_taxonomy() -> None:
    async with session_scope() as session:
        existing = await session.scalar(
            select(Taxonomy).where(
                Taxonomy.vertical == taxonomy.VERTICAL,
                Taxonomy.version == taxonomy.TAXONOMY_VERSION,
            )
        )
        if existing:
            existing.tags = taxonomy.as_rows()
            print(f"= taxonomy v{taxonomy.TAXONOMY_VERSION} refreshed")
            return
        session.add(
            Taxonomy(
                vertical=taxonomy.VERTICAL,
                version=taxonomy.TAXONOMY_VERSION,
                tags=taxonomy.as_rows(),
                is_active=True,
            )
        )
        print(f"+ taxonomy v{taxonomy.TAXONOMY_VERSION} ({len(taxonomy.TAGS)} tags)")


async def seed_channels() -> None:
    pack_file = ROOT / "channels_pack.txt"
    handles = (
        load_handles_from_text(pack_file) if pack_file.exists() else _prototype_channels()
    )
    cursors = _prototype_cursors()
    if not handles:
        return

    async with session_scope() as session:
        known = set((await session.execute(select(Channel.tg_handle))).scalars())
        added = 0
        for handle in handles:
            if handle in known:
                continue
            session.add(
                Channel(
                    tg_handle=handle,
                    is_shared_pack=True,
                    monitoring_method=MTPROTO,
                    # The monitoring account is assumed to be a member already
                    # (the prototype was reading these). If it is not, set the
                    # status to pending_join and let the rate-limited queue
                    # handle it.
                    status=MONITORED,
                    last_seen_message_id=cursors.get(handle, 0),
                )
            )
            added += 1
        print(f"+ {added} channel(s) added, {len(known)} already present")
        if cursors:
            print(f"= carried over {len(cursors)} cursor(s) from state.json")


async def main() -> None:
    await seed_taxonomy()
    await seed_channels()
    print("done")


if __name__ == "__main__":
    asyncio.run(main())
