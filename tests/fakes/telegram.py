"""Fake Bot API client and helpers to build aiogram updates."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from aiogram.exceptions import TelegramForbiddenError, TelegramRetryAfter
from aiogram.methods import SendMessage
from aiogram.types import CallbackQuery, Chat, Message, Update, User


@dataclass
class SentCall:
    method: str
    chat_id: int | None
    text: str | None = None
    kwargs: dict[str, Any] = field(default_factory=dict)


class FakeBot:
    """Records outbound Bot API calls. Can be scripted to raise flood/forbid errors."""

    def __init__(self) -> None:
        self.calls: list[SentCall] = []
        self._raise_retry_after: int | None = None
        self._forbid_chats: set[int] = set()
        self._invoice_links: list[dict[str, Any]] = []
        self.id = 1
        self.token = "123456:fake"

    def raise_retry_after_once(self, seconds: int = 3) -> None:
        self._raise_retry_after = seconds

    def forbid(self, chat_id: int) -> None:
        self._forbid_chats.add(chat_id)

    def _maybe_raise(self, chat_id: int | None) -> None:
        if chat_id is not None and chat_id in self._forbid_chats:
            raise TelegramForbiddenError(
                method=SendMessage(chat_id=chat_id, text="x"),
                message="Forbidden: bot was blocked by the user",
            )
        if self._raise_retry_after is not None:
            wait = self._raise_retry_after
            self._raise_retry_after = None
            raise TelegramRetryAfter(
                method=SendMessage(chat_id=chat_id or 0, text="x"),
                message="Too Many Requests",
                retry_after=wait,
            )

    async def send_message(self, chat_id: int, text: str, **kwargs: Any) -> Message:
        self._maybe_raise(chat_id)
        self.calls.append(SentCall("send_message", chat_id, text, kwargs))
        return _message(chat_id, text)

    async def answer_invoice(self, chat_id: int, **kwargs: Any) -> Message:
        self._maybe_raise(chat_id)
        self.calls.append(SentCall("answer_invoice", chat_id, kwargs.get("title"), kwargs))
        return _message(chat_id, kwargs.get("title") or "invoice")

    async def create_invoice_link(self, **kwargs: Any) -> str:
        self._invoice_links.append(kwargs)
        self.calls.append(
            SentCall("create_invoice_link", None, kwargs.get("title"), kwargs)
        )
        return "https://t.me/invoice/fake"

    async def edit_message_text(self, text: str, **kwargs: Any) -> Message:
        chat_id = kwargs.get("chat_id")
        self._maybe_raise(chat_id)
        self.calls.append(SentCall("edit_message_text", chat_id, text, kwargs))
        return _message(chat_id or 0, text)

    async def edit_message_reply_markup(self, **kwargs: Any) -> Message:
        chat_id = kwargs.get("chat_id")
        self.calls.append(SentCall("edit_message_reply_markup", chat_id, None, kwargs))
        return _message(chat_id or 0, "")

    async def edit_user_star_subscription(self, **kwargs: Any) -> bool:
        self.calls.append(
            SentCall("edit_user_star_subscription", kwargs.get("user_id"), None, kwargs)
        )
        return True

    async def get_file(self, file_id: str) -> Any:
        class _F:
            file_path = "fake.pdf"

        return _F()

    async def download_file(self, file_path: str) -> Any:
        class _B:
            def read(self) -> bytes:
                return b"%PDF-fake"

        return _B()

    @property
    def texts(self) -> list[str]:
        return [c.text or "" for c in self.calls if c.method == "send_message"]

    @property
    def session(self) -> FakeBot:
        return self


def _user(
    telegram_id: int,
    *,
    username: str | None = "tester",
    language_code: str | None = "uk",
    first_name: str = "Test",
) -> User:
    return User(
        id=telegram_id,
        is_bot=False,
        first_name=first_name,
        username=username,
        language_code=language_code,
    )


def _chat(telegram_id: int) -> Chat:
    return Chat(id=telegram_id, type="private")


def _message(chat_id: int, text: str, *, from_user: User | None = None) -> Message:
    user = from_user or _user(chat_id)
    return Message(
        message_id=1,
        date=datetime.now(UTC),
        chat=_chat(chat_id),
        from_user=user,
        text=text,
    )


def make_message(
    telegram_id: int,
    text: str,
    *,
    username: str | None = "tester",
    language_code: str | None = "uk",
) -> Message:
    user = _user(telegram_id, username=username, language_code=language_code)
    msg = _message(telegram_id, text, from_user=user)
    return msg


def make_callback(
    telegram_id: int,
    data: str,
    *,
    username: str | None = "tester",
    language_code: str | None = "uk",
) -> CallbackQuery:
    user = _user(telegram_id, username=username, language_code=language_code)
    msg = _message(telegram_id, "card", from_user=user)
    return CallbackQuery(
        id="cb1",
        from_user=user,
        chat_instance="ci",
        data=data,
        message=msg,
    )


def make_update_message(telegram_id: int, text: str, **kwargs: Any) -> Update:
    return Update(update_id=1, message=make_message(telegram_id, text, **kwargs))
