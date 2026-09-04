"""
One-time interactive login for the MTProto monitoring account.

Run this once, interactively, before starting the worker:

    docker compose run --rm -it worker python -m scripts.login

Use the DEDICATED monitoring account, not a personal one. The session file it
writes to ./sessions/ is equivalent to full access to that account -- anyone
holding it can read its chats and act as it. It is gitignored; back it up
encrypted, and never share it.
"""

from __future__ import annotations

import asyncio

from oppfilter.collector import make_client
from oppfilter.config import get_settings


async def main() -> None:
    settings = get_settings()
    print(f"Session file: {settings.session_path}.session")
    client = make_client()
    await client.start()  # prompts for phone, code, and 2FA password
    me = await client.get_me()
    print(f"Logged in as: {me.first_name} (@{me.username}) id={me.id}")
    print(
        "\nReminder: this account must only ever READ. The worker never sends, "
        "reacts, or joins groups from it."
    )
    await client.disconnect()


if __name__ == "__main__":
    asyncio.run(main())
