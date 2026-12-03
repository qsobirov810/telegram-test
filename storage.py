from __future__ import annotations

import json
from typing import Any

import aiosqlite
from aiogram.fsm.state import State
from aiogram.fsm.storage.base import BaseStorage, StateType, StorageKey


class SQLiteStorage(BaseStorage):
    """Persistent FSM storage backed by SQLite so multiple WSGI/Passenger workers share state."""

    def __init__(self, db_path: str) -> None:
        self.db_path = db_path
        self._initialized = False

    async def _ensure_table(self, db: aiosqlite.Connection) -> None:
        await db.execute("PRAGMA busy_timeout = 5000;")
        if not self._initialized:
            await db.execute("PRAGMA journal_mode = WAL;")
            await db.execute(
                """
                CREATE TABLE IF NOT EXISTS fsm_storage (
                    storage_key TEXT PRIMARY KEY,
                    state TEXT,
                    data TEXT NOT NULL DEFAULT '{}'
                );
                """
            )
            await db.commit()
            self._initialized = True

    @staticmethod
    def _make_key(key: StorageKey) -> str:
        return f"{key.bot_id}:{key.chat_id}:{key.user_id}:{key.thread_id or ''}:{key.business_connection_id or ''}:{key.destiny}"

    async def set_state(self, key: StorageKey, state: StateType = None) -> None:
        state_str = state.state if isinstance(state, State) else state
        s_key = self._make_key(key)
        async with aiosqlite.connect(self.db_path) as db:
            await self._ensure_table(db)
            await db.execute(
                """
                INSERT INTO fsm_storage (storage_key, state, data)
                VALUES (?, ?, '{}')
                ON CONFLICT(storage_key) DO UPDATE SET state = excluded.state;
                """,
                (s_key, state_str),
            )
            await db.commit()

    async def get_state(self, key: StorageKey) -> str | None:
        s_key = self._make_key(key)
        async with aiosqlite.connect(self.db_path) as db:
            await self._ensure_table(db)
            async with db.execute(
                "SELECT state FROM fsm_storage WHERE storage_key = ?;", (s_key,)
            ) as cur:
                row = await cur.fetchone()
                return row[0] if row else None

    async def set_data(self, key: StorageKey, data: dict[str, Any]) -> None:
        s_key = self._make_key(key)
        payload = json.dumps(data, ensure_ascii=False)
        async with aiosqlite.connect(self.db_path) as db:
            await self._ensure_table(db)
            await db.execute(
                """
                INSERT INTO fsm_storage (storage_key, state, data)
                VALUES (?, NULL, ?)
                ON CONFLICT(storage_key) DO UPDATE SET data = excluded.data;
                """,
                (s_key, payload),
            )
            await db.commit()

    async def get_data(self, key: StorageKey) -> dict[str, Any]:
        s_key = self._make_key(key)
        async with aiosqlite.connect(self.db_path) as db:
            await self._ensure_table(db)
            async with db.execute(
                "SELECT data FROM fsm_storage WHERE storage_key = ?;", (s_key,)
            ) as cur:
                row = await cur.fetchone()
                if not row or not row[0]:
                    return {}
                return json.loads(row[0])

    async def close(self) -> None:
        return None
