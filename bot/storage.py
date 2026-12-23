"""The bot's own database.

* `tg_user`: which Telegram account has confirmed which phone number.
* `order_seen`: for notifications, the status, paid amount and 3D link of each order as that
  customer was last told. It is a memory of what was already announced, not a copy of MES
  data: everything shown to a customer is still read from MES at that moment.
* `baseline`: customers whose orders have been recorded once, so that linking an account
  does not produce a burst of old news.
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
CREATE TABLE IF NOT EXISTS order_seen (
    tg_id    INTEGER NOT NULL,
    order_id INTEGER NOT NULL,
    status   TEXT NOT NULL,
    paid     INTEGER NOT NULL,
    link     TEXT,
    PRIMARY KEY (tg_id, order_id)
);
CREATE TABLE IF NOT EXISTS baseline (
    tg_id INTEGER PRIMARY KEY,
    at    TEXT NOT NULL
);
"""


class Storage:
    def __init__(self, path: str) -> None:
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        # One connection, used from worker threads one call at a time (see `_run`).
        self._db = sqlite3.connect(path, check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(_SCHEMA)
        # A database made before 3D links existed has no `link` column. Rows that were already
        # there keep NULL in it, which the notifier reads as "never looked at": it records the
        # current link quietly instead of announcing every link that was already open.
        if "link" not in {row[1] for row in self._db.execute("PRAGMA table_info(order_seen)")}:
            self._db.execute("ALTER TABLE order_seen ADD COLUMN link TEXT")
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
        # A (re)link may be a different phone: whatever was announced before no longer applies.
        await self._forget_orders(tg_id)
        await self._run(
            "INSERT INTO tg_user (tg_id, phone, first_name, username, linked_at) VALUES (?, ?, ?, ?, ?) "
            "ON CONFLICT (tg_id) DO UPDATE SET phone = excluded.phone, first_name = excluded.first_name, "
            "username = excluded.username, linked_at = excluded.linked_at",
            (tg_id, phone, first_name, username, datetime.now(UTC).isoformat(timespec="seconds")),
        )

    async def unlink(self, tg_id: int) -> bool:
        had = await self.phone_of(tg_id) is not None
        await self._run("DELETE FROM tg_user WHERE tg_id = ?", (tg_id,))
        await self._forget_orders(tg_id)
        return had

    # ───────── notifications ─────────

    async def links(self) -> list[tuple[int, str]]:
        """Every linked account: (Telegram id, phone)."""
        return [(r[0], r[1]) for r in await self._run("SELECT tg_id, phone FROM tg_user ORDER BY tg_id")]

    async def is_baselined(self, tg_id: int) -> bool:
        return bool(await self._run("SELECT 1 FROM baseline WHERE tg_id = ?", (tg_id,)))

    async def mark_baselined(self, tg_id: int) -> None:
        await self._run(
            "INSERT OR REPLACE INTO baseline (tg_id, at) VALUES (?, ?)",
            (tg_id, datetime.now(UTC).isoformat(timespec="seconds")),
        )

    async def seen(self, tg_id: int) -> dict[int, tuple[str, int, str | None]]:
        """order id -> (status, paid, 3D link) as last announced to this customer. The link is
        "" when there was none, and None when it has never been looked at (see `__init__`)."""
        rows = await self._run("SELECT order_id, status, paid, link FROM order_seen WHERE tg_id = ?", (tg_id,))
        return {r[0]: (r[1], r[2], r[3]) for r in rows}

    async def save_seen(self, tg_id: int, order_id: int, status: str, paid: int, link: str) -> None:
        await self._run(
            "INSERT OR REPLACE INTO order_seen (tg_id, order_id, status, paid, link) VALUES (?, ?, ?, ?, ?)",
            (tg_id, order_id, status, paid, link),
        )

    async def _forget_orders(self, tg_id: int) -> None:
        await self._run("DELETE FROM order_seen WHERE tg_id = ?", (tg_id,))
        await self._run("DELETE FROM baseline WHERE tg_id = ?", (tg_id,))

    def close(self) -> None:
        self._db.close()
