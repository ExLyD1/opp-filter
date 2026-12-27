"""Optional Sentry. Does nothing unless SENTRY_DSN is set. Never sends PII."""

from __future__ import annotations

import hashlib
import logging

log = logging.getLogger(__name__)


def _hash_user(user_id: object) -> str:
    return hashlib.sha256(str(user_id).encode("utf-8")).hexdigest()[:16]


def _before_send(event, hint):
    del hint
    event.pop("request", None)
    extra = event.get("extra")
    if isinstance(extra, dict):
        extra.pop("message", None)
        extra.pop("text", None)
        extra.pop("body", None)
    logentry = event.get("logentry")
    if isinstance(logentry, dict):
        logentry["message"] = "[redacted]"
        logentry.pop("params", None)
    if "message" in event:
        event["message"] = "[redacted]"
    user = event.get("user")
    if isinstance(user, dict) and user.get("id") is not None:
        event["user"] = {"id": _hash_user(user.get("id"))}
    return event


def init_sentry() -> None:
    from oppfilter.config import get_settings

    dsn = (get_settings().sentry_dsn or "").strip()
    if not dsn:
        return
    try:
        import sentry_sdk
    except ImportError:
        log.warning("SENTRY_DSN is set but sentry-sdk is not installed")
        return
    sentry_sdk.init(
        dsn=dsn,
        send_default_pii=False,
        before_send=_before_send,
    )
