"""HTML escaping for Telegram's parse_mode="HTML"."""

from __future__ import annotations


def escape_html(text: str) -> str:
    """
    Escape for Telegram's HTML parse mode.

    Everything interpolated into a message is untrusted: post text and channel
    titles come from channel owners, profile fields come from the user's own
    bio or CV as read by the model. An unescaped "<" doesn't just look wrong --
    it makes parse_mode="HTML" reject the whole message.
    """
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
