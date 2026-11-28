from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterable, Iterator

from .timeutil import iso, now_utc

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS accounts (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    name                TEXT NOT NULL,
    provider            TEXT NOT NULL DEFAULT 'chaoxing',
    phone_enc           TEXT,
    phone_hint          TEXT NOT NULL DEFAULT '',
    password_enc        TEXT,
    remember_password   INTEGER NOT NULL DEFAULT 0,
    cookie_enc          TEXT,
    cookie_saved_at     TEXT,
    enabled             INTEGER NOT NULL DEFAULT 1,
    status              TEXT NOT NULL DEFAULT 'new',
    status_message      TEXT NOT NULL DEFAULT '',
    last_attempt_at     TEXT,
    last_scan_at        TEXT,
    last_success_at     TEXT,
    next_scan_at        TEXT,
    consecutive_failures INTEGER NOT NULL DEFAULT 0,
    cooldown_until      TEXT,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS account_settings (
    account_id          INTEGER PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
    poll_interval_min   INTEGER NOT NULL DEFAULT 60,
    email_to            TEXT NOT NULL DEFAULT '',
    email_enabled       INTEGER NOT NULL DEFAULT 1,
    remind_offsets      TEXT NOT NULL DEFAULT '[4320,1440,240,60]',
    dnd_start           TEXT NOT NULL DEFAULT '23:00',
    dnd_end             TEXT NOT NULL DEFAULT '07:30',
    scan_all_courses    INTEGER NOT NULL DEFAULT 0,
    max_courses         INTEGER NOT NULL DEFAULT 20,
    include_overdue     INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS account_courses (
    account_id          INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    courseid            TEXT NOT NULL,
    clazzid             TEXT NOT NULL,
    cpi                 TEXT NOT NULL,
    name                TEXT NOT NULL,
    teacher             TEXT NOT NULL DEFAULT '',
    selected            INTEGER NOT NULL DEFAULT 1,
    last_seen_at        TEXT NOT NULL,
    PRIMARY KEY (account_id, courseid, clazzid)
);

CREATE TABLE IF NOT EXISTS assignments (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id          INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    course_key          TEXT NOT NULL,
    course_name         TEXT NOT NULL,
    work_key            TEXT NOT NULL,
    title               TEXT NOT NULL,
    status              TEXT NOT NULL DEFAULT '',
    url                 TEXT NOT NULL DEFAULT '',
    deadline            TEXT,
    deadline_source     TEXT NOT NULL DEFAULT '',
    active              INTEGER NOT NULL DEFAULT 1,
    completed           INTEGER NOT NULL DEFAULT 0,
    ignored             INTEGER NOT NULL DEFAULT 0,
    first_seen_at       TEXT NOT NULL,
    last_seen_at        TEXT NOT NULL,
    detail_checked_at   TEXT,
    UNIQUE(account_id, course_key, work_key)
);
CREATE INDEX IF NOT EXISTS idx_assignments_pending
    ON assignments(account_id, active, completed, deadline);

CREATE TABLE IF NOT EXISTS reminders (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id          INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    assignment_id       INTEGER NOT NULL REFERENCES assignments(id) ON DELETE CASCADE,
    offset_min          INTEGER NOT NULL,
    status              TEXT NOT NULL,
    email_to            TEXT NOT NULL DEFAULT '',
    subject             TEXT NOT NULL DEFAULT '',
    error               TEXT NOT NULL DEFAULT '',
    created_at          TEXT NOT NULL,
    sent_at             TEXT,
    UNIQUE(account_id, assignment_id, offset_min)
);
CREATE INDEX IF NOT EXISTS idx_reminders_created ON reminders(created_at);

CREATE TABLE IF NOT EXISTS events (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    account_id          INTEGER REFERENCES accounts(id) ON DELETE SET NULL,
    level               TEXT NOT NULL DEFAULT 'info',
    kind                TEXT NOT NULL DEFAULT 'system',
    message             TEXT NOT NULL,
    created_at          TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_events_created ON events(created_at);

CREATE TABLE IF NOT EXISTS sessions (
    token_hash          TEXT PRIMARY KEY,
    csrf                TEXT NOT NULL,
    created_at          TEXT NOT NULL,
    expires_at          TEXT NOT NULL,
    ip                  TEXT NOT NULL DEFAULT '',
    user_agent          TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS auth_attempts (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    ip                  TEXT NOT NULL,
    at                  TEXT NOT NULL,
    ok                  INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key                 TEXT PRIMARY KEY,
    value               TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS meta (
    key                 TEXT PRIMARY KEY,
    value               TEXT NOT NULL
);
"""


class Database:
    def __init__(self, path: Path):
        self.path = path

    def connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path, timeout=10, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=5000")
        return conn

    def init(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as conn:
            conn.executescript(SCHEMA)
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(accounts)")}
            if "last_attempt_at" not in columns:
                conn.execute("ALTER TABLE accounts ADD COLUMN last_attempt_at TEXT")
            conn.execute(
                "INSERT OR IGNORE INTO meta(key, value) VALUES('schema_version', '1')"
            )
            conn.commit()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        conn = self.connect()
        try:
            conn.execute("BEGIN IMMEDIATE")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def execute(self, sql: str, params: Iterable[Any] = ()) -> int:
        with self.connect() as conn:
            cur = conn.execute(sql, tuple(params))
            conn.commit()
            return cur.lastrowid

    def executemany(self, sql: str, rows: Iterable[Iterable[Any]]) -> None:
        with self.connect() as conn:
            conn.executemany(sql, rows)
            conn.commit()

    def query(self, sql: str, params: Iterable[Any] = ()) -> list[dict]:
        with self.connect() as conn:
            return [dict(r) for r in conn.execute(sql, tuple(params)).fetchall()]

    def query_one(self, sql: str, params: Iterable[Any] = ()) -> dict | None:
        with self.connect() as conn:
            row = conn.execute(sql, tuple(params)).fetchone()
            return dict(row) if row else None

    # ---------- settings helpers ----------

    def get_setting(self, key: str, default: str = "") -> str:
        row = self.query_one("SELECT value FROM settings WHERE key=?", (key,))
        return row["value"] if row else default

    def set_setting(self, key: str, value: str) -> None:
        self.execute(
            "INSERT INTO settings(key, value) VALUES(?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (key, value),
        )

    def get_json(self, key: str, default: Any = None) -> Any:
        raw = self.get_setting(key, "")
        if not raw:
            return default
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            return default

    def set_json(self, key: str, value: Any) -> None:
        self.set_setting(key, json.dumps(value, ensure_ascii=False, separators=(",", ":")))

    def log(self, level: str, kind: str, message: str, account_id: int | None = None) -> None:
        self.execute(
            "INSERT INTO events(account_id, level, kind, message, created_at) "
            "VALUES(?, ?, ?, ?, ?)",
            (account_id, level, kind, message[:1000], iso(now_utc())),
        )

    def prune(self) -> None:
        from datetime import timedelta

        now = now_utc()
        self.execute("DELETE FROM sessions WHERE expires_at < ?", (iso(now),))
        self.execute(
            "DELETE FROM auth_attempts WHERE at < ?", (iso(now - timedelta(days=1)),)
        )
        self.execute("DELETE FROM events WHERE created_at < ?", (iso(now - timedelta(days=30)),))
