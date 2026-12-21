"""
Read-only check of the monitoring account. The owner runs this (human gate H1).

Prints only: authorized yes/no, is_bot, premium, whether a username exists,
and the last 2 digits of the phone. Never the full phone, never hashes.

    python -m scripts.verify_account
    python -m scripts.verify_account --dry-run
"""

from __future__ import annotations

import argparse
import asyncio
import random
import sys

from sqlalchemy import select
from telethon.errors import ChannelPrivateError, FloodWaitError, RPCError

from oppfilter.collector import make_client
from oppfilter.config import get_settings
from oppfilter.db import session_scope
from oppfilter.models import Channel


def _phone_tail(phone: str | None) -> str:
    if not phone:
        return "??"
    digits = "".join(c for c in str(phone) if c.isdigit())
    return digits[-2:] if len(digits) >= 2 else "??"


async def verify(client, *, sleep=asyncio.sleep, check_channels: bool = True) -> int:
    settings = get_settings()
    await client.connect()
    try:
        authorized = await client.is_user_authorized()
        print(f"authorized: {'yes' if authorized else 'no'}")
        if not authorized:
            return 1
        me = await client.get_me()
        print(f"is_bot: {bool(getattr(me, 'bot', False) or getattr(me, 'is_bot', False))}")
        print(f"premium: {bool(getattr(me, 'premium', False))}")
        print(f"username_set: {bool(getattr(me, 'username', None))}")
        print(f"phone_last2: {_phone_tail(getattr(me, 'phone', None))}")

        personal = settings.personal_tg_id_list
        if not personal:
            print("warning: PERSONAL_TG_IDS is unset; personal-id check skipped")
        elif getattr(me, "id", None) in personal:
            print("error: this session belongs to a personal account id")
            return 1

        if not check_channels:
            return 0

        async with session_scope() as session:
            handles = list(
                (
                    await session.execute(
                        select(Channel.tg_handle).where(Channel.is_shared_pack.is_(True))
                    )
                ).scalars()
            )

        print("handle\tstatus")
        for handle in handles:
            try:
                entity = await client.get_entity(handle)
                async for _ in client.iter_messages(entity, limit=1):
                    break
                print(f"{handle}\tOK")
            except FloodWaitError as e:
                print(f"{handle}\tFLOOD wait={e.seconds}s")
                print("stopping on FloodWait")
                return 1
            except ChannelPrivateError:
                print(f"{handle}\tPRIVATE")
            except (ValueError, RPCError):
                print(f"{handle}\tNOT_FOUND")
            await sleep(random.uniform(2, 5))
        return 0
    finally:
        await client.disconnect()


async def _amain(dry_run: bool) -> int:
    if dry_run:
        from tests.fakes.telethon import FakeTelethonClient

        client = FakeTelethonClient()
        return await verify(client, check_channels=False)
    client = make_client()
    return await verify(client)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)
    return asyncio.run(_amain(args.dry_run))


if __name__ == "__main__":
    sys.exit(main())
