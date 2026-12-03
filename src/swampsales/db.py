"""SQLite access: schema and a thread-offloading runner."""

import asyncio
import sqlite3
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

T = TypeVar("T")

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    tg_user_id    TEXT PRIMARY KEY,
    email         TEXT NOT NULL,
    first_name    TEXT NOT NULL DEFAULT '',
    last_name     TEXT NOT NULL DEFAULT '',
    groups        TEXT NOT NULL DEFAULT '[]',
    role          TEXT NOT NULL DEFAULT 'read_only'
                  CHECK (role IN ('read_only', 'editor', 'admin')),
    theme         TEXT CHECK (theme IN ('light', 'dark')),
    last_location TEXT,
    first_seen    TEXT NOT NULL,
    last_seen     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS companies (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    name           TEXT NOT NULL,
    industry       TEXT NOT NULL,
    website        TEXT NOT NULL DEFAULT '',
    hq_city        TEXT NOT NULL DEFAULT '',
    hq_country     TEXT NOT NULL DEFAULT '',
    employees      INTEGER NOT NULL DEFAULT 0,
    annual_revenue INTEGER NOT NULL DEFAULT 0,
    deal_stage     TEXT NOT NULL CHECK (deal_stage IN
                   ('Prospect', 'Qualified', 'Proposal', 'Negotiation', 'Won', 'Lost')),
    deal_value     INTEGER NOT NULL DEFAULT 0,
    account_owner  TEXT NOT NULL DEFAULT '',
    contact_name   TEXT NOT NULL DEFAULT '',
    contact_email  TEXT NOT NULL DEFAULT '',
    contact_phone  TEXT NOT NULL DEFAULT '',
    notes          TEXT NOT NULL DEFAULT '',
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL,
    updated_by     TEXT NOT NULL
);
"""


class Database:
    """Opens a connection per call and runs it in a worker thread."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def connect(self) -> sqlite3.Connection:
        """A new connection with Row results and foreign keys on."""
        conn = sqlite3.connect(self.path, timeout=5)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        return conn

    def init(self) -> None:
        """Create the parent directory and schema."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        conn = self.connect()
        try:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(SCHEMA)
            conn.commit()
        finally:
            conn.close()

    def call(self, fn: Callable[..., T], *args: Any) -> T:
        """Run `fn(conn, *args)` synchronously in one transaction."""
        conn = self.connect()
        try:
            with conn:
                return fn(conn, *args)
        finally:
            conn.close()

    async def run(self, fn: Callable[..., T], *args: Any) -> T:
        """Run `fn(conn, *args)` in a worker thread."""
        return await asyncio.to_thread(self.call, fn, *args)
