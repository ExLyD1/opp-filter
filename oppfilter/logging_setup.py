"""Structured logs and secret redaction."""

from __future__ import annotations

import logging
import re

TOKEN_RE = re.compile(r"\d{6,}:[A-Za-z0-9_-]{20,}")
ANTHROPIC_RE = re.compile(r"sk-ant-[A-Za-z0-9_-]+")
HEX_RE = re.compile(r"\b[a-fA-F0-9]{64,}\b")


class RedactFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        msg = record.getMessage()
        redacted = TOKEN_RE.sub("[bot-token]", msg)
        redacted = ANTHROPIC_RE.sub("[anthropic-key]", redacted)
        redacted = HEX_RE.sub("[hex]", redacted)
        if redacted != msg:
            record.msg = redacted
            record.args = ()
        return True


def setup_logging(level: str = "INFO") -> None:
    logging.basicConfig(
        level=getattr(logging, level.upper(), logging.INFO),
        format="%(asctime)s level=%(levelname)s logger=%(name)s %(message)s",
    )
    root = logging.getLogger()
    if not any(isinstance(f, RedactFilter) for f in root.filters):
        root.addFilter(RedactFilter())
    logging.getLogger("telethon").setLevel(logging.WARNING)
