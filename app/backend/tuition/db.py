from __future__ import annotations

import json
import sqlite3
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from .config import DATA_DIR, DB_PATH

_lock = threading.RLock()
_initialized = False


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    return conn


@contextmanager
def tx() -> Iterator[sqlite3.Connection]:
    with _lock:
        conn = connect()
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()


def migrate() -> None:
    global _initialized
    with _lock:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        migrations = sorted((Path(__file__).resolve().parent.parent / "migrations").glob("*.sql"))
        conn = connect()
        try:
            conn.execute(
                "CREATE TABLE IF NOT EXISTS schema_migrations (version TEXT PRIMARY KEY, applied_at TEXT NOT NULL)"
            )
            applied = {row["version"] for row in conn.execute("SELECT version FROM schema_migrations")}
            for path in migrations:
                if path.name in applied:
                    continue
                conn.executescript(path.read_text(encoding="utf-8"))
                conn.execute(
                    "INSERT INTO schema_migrations(version, applied_at) VALUES (?, ?)",
                    (path.name, utcnow()),
                )
            conn.commit()
        finally:
            conn.close()
        _initialized = True
        _ensure_profile_row()


def _ensure_profile_row() -> None:
    conn = connect()
    try:
        row = conn.execute("SELECT id FROM learner_profile WHERE id = 1").fetchone()
        if not row:
            conn.execute(
                """
                INSERT INTO learner_profile(id, nickname, grade, board, preferred_language, speech_speed,
                  short_explanations, low_distraction, movement_breaks, encouragement, continuous_mode, mastery_needed, updated_at)
                VALUES (1, 'Student', '7', 'CBSE', 'en', 1.0, 1, 1, 1, 'gentle', 1, 2, ?)
                """,
                (utcnow(),),
            )
            conn.commit()
    finally:
        conn.close()


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return {k: row[k] for k in row.keys()}


def rows(result: sqlite3.Cursor) -> list[dict[str, Any]]:
    return [{k: r[k] for k in r.keys()} for r in result.fetchall()]


def get_setting(key: str, default: str | None = None) -> str | None:
    with tx() as conn:
        row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    with tx() as conn:
        conn.execute(
            "INSERT INTO settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def loads(value: str | None, default: Any) -> Any:
    if not value:
        return default
    return json.loads(value)
