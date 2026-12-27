"""Scriptable Telethon stand-in. Never opens a network connection."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any


class FakeFloodWaitError(Exception):
    def __init__(self, seconds: int) -> None:
        super().__init__(f"flood {seconds}")
        self.seconds = seconds


class FakeChannelPrivateError(Exception):
    pass


class FakeUsernameNotOccupiedError(Exception):
    pass


@dataclass
class FakeEntity:
    id: int
    title: str
    broadcast: bool = True
    username: str | None = None


@dataclass
class FakeMessage:
    id: int
    text: str | None
    date: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass
class FakeMe:
    id: int
    bot: bool = False
    premium: bool = False
    username: str | None = "monitor"
    phone: str | None = "38000000046"
    is_bot: bool = False


class FakeTelethonClient:
    """Records every MTProto-shaped call. JoinChannelRequest is counted, never sent."""

    def __init__(
        self,
        *,
        authorized: bool = True,
        me: FakeMe | None = None,
        entities: dict[str, FakeEntity] | None = None,
        messages: dict[str, list[FakeMessage]] | None = None,
        errors: dict[str, Exception] | None = None,
        connect_error: Exception | None = None,
    ) -> None:
        self.authorized = authorized
        self.me = me or FakeMe(id=999001)
        self.entities = entities or {}
        self.messages = messages or {}
        self.errors = errors or {}
        self.connect_error = connect_error
        self.connected = False
        self.connect_count = 0
        self.disconnect_count = 0
        self.calls: list[tuple[str, Any]] = []
        self.join_requests: list[Any] = []
        self._drop_next = False

    def drop_next_call(self) -> None:
        self._drop_next = True

    async def connect(self) -> None:
        self.connect_count += 1
        self.calls.append(("connect", None))
        if self.connect_error is not None:
            raise self.connect_error
        self.connected = True

    async def disconnect(self) -> None:
        self.disconnect_count += 1
        self.connected = False
        self.calls.append(("disconnect", None))

    def is_connected(self) -> bool:
        return self.connected

    async def is_user_authorized(self) -> bool:
        self.calls.append(("is_user_authorized", None))
        return self.authorized

    async def get_me(self) -> FakeMe:
        self.calls.append(("get_me", None))
        return self.me

    def _check_drop(self) -> None:
        if self._drop_next:
            self._drop_next = False
            self.connected = False
            raise ConnectionError("simulated drop")

    async def get_entity(self, handle: str) -> FakeEntity:
        self._check_drop()
        key = str(handle).lstrip("@")
        self.calls.append(("get_entity", key))
        if key in self.errors:
            raise self.errors[key]
        if key not in self.entities:
            raise ValueError(f"no entity {key}")
        return self.entities[key]

    async def iter_messages(self, entity: Any, min_id: int = 0, limit: int = 40):
        self._check_drop()
        handle = getattr(entity, "username", None) or str(getattr(entity, "id", entity))
        self.calls.append(("iter_messages", handle))
        key = None
        for h, ent in self.entities.items():
            if ent is entity or ent.id == getattr(entity, "id", None):
                key = h
                break
        if key and key in self.errors:
            raise self.errors[key]
        rows = list(self.messages.get(key or "", []))
        rows = [m for m in rows if m.id > min_id][:limit]
        for m in rows:
            yield m

    async def __call__(self, request: Any) -> Any:
        name = type(request).__name__
        self.calls.append(("request", name))
        if "JoinChannel" in name:
            self.join_requests.append(request)
        return True
