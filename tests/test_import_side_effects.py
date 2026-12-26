"""Entrypoint imports must not open network clients or sessions."""

from __future__ import annotations

import os
import subprocess
import sys


def test_entrypoints_import_without_network():
    env = os.environ.copy()
    env.setdefault("BOT_TOKEN", "123456:test-token")
    env.setdefault("TG_API_ID", "2040")
    env.setdefault("TG_API_HASH", "test")
    env.setdefault("ANTHROPIC_API_KEY", "test")
    code = (
        "import oppfilter.bot.__main__\n"
        "import oppfilter.collector\n"
        "import oppfilter.llm\n"
        "import oppfilter.worker\n"
        "assert oppfilter.llm._client is None\n"
    )
    subprocess.check_call([sys.executable, "-c", code], env=env)
