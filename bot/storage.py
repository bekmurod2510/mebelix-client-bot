"""The bot's own database: which Telegram account has confirmed which phone number.

This is the only thing the bot stores. Orders, clients and payments stay in MES and are
read from it on every request, so there is nothing here that can go stale.
"""

import asyncio
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS tg_user (
    tg_id      INTEGER PRIMARY KEY,
    phone      TEXT NOT NULL,
    first_name TEXT,
    username   TEXT,
    linked_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS ix_tg_user_phone ON tg_user (phone);
"""


class Storage:
    def __init__(self, path: str) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        # One connection, used from worker threads one call at a time (see `_run`).
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(_SCHEMA)
        self._db.commit()
        self._lock = asyncio.Lock()

    async def _run(self, sql: str, params: tuple = ()) -> list[tuple]:
        def work() -> list[tuple]:
            cur = self._db.execute(sql, params)
            rows = cur.fetchall()
            self._db.commit()
            return rows

        async with self._lock:
            return await asyncio.to_thread(work)

    async def phone_of(self, tg_id: int) -> str | None:
        rows = await self._run("SELECT phone FROM tg_user WHERE tg_id = ?", (tg_id,))
        return rows[0][0] if rows else None

    async def link(self, tg_id: int, phone: str, first_name: str | None, username: str | None) -> None:
        await self._run(
            "INSERT INTO tg_user (tg_id, phone, first_name, username, linked_at) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT (tg_id) DO UPDATE SET phone = excluded.phone, first_name = excluded.first_name, "
            "username = excluded.username, linked_at = excluded.linked_at",
            (tg_id, phone, first_name, username, datetime.now(UTC).isoformat(timespec="seconds")),
        )

    async def unlink(self, tg_id: int) -> bool:
        had = await self.phone_of(tg_id) is not None
        await self._run("DELETE FROM tg_user WHERE tg_id = ?", (tg_id,))
        return had

    def close(self) -> None:
        self._db.close()
