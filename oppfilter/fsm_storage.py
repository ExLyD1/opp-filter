"""Tiny Postgres-backed aiogram FSM storage."""

from __future__ import annotations

from typing import Any

from aiogram.fsm.state import State
from aiogram.fsm.storage.base import BaseStorage, StateType, StorageKey

from oppfilter.db import session_scope
from oppfilter.models import FsmState


def _key(key: StorageKey) -> str:
    return f"{key.bot_id}:{key.chat_id}:{key.user_id}:{key.destiny}"


class PostgresStorage(BaseStorage):
    async def set_state(self, key: StorageKey, state: StateType = None) -> None:
        value = state.state if isinstance(state, State) else state
        async with session_scope() as session:
            row = await session.get(FsmState, _key(key))
            if row is None:
                session.add(FsmState(key=_key(key), state=value, data={}))
            else:
                row.state = value

    async def get_state(self, key: StorageKey) -> str | None:
        async with session_scope() as session:
            row = await session.get(FsmState, _key(key))
            return row.state if row else None

    async def set_data(self, key: StorageKey, data: dict[str, Any]) -> None:
        async with session_scope() as session:
            row = await session.get(FsmState, _key(key))
            if row is None:
                session.add(FsmState(key=_key(key), state=None, data=dict(data)))
            else:
                row.data = dict(data)

    async def get_data(self, key: StorageKey) -> dict[str, Any]:
        async with session_scope() as session:
            row = await session.get(FsmState, _key(key))
            return dict(row.data) if row and row.data else {}

    async def close(self) -> None:
        return None
