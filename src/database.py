"""SQLite storage using only the standard library (``sqlite3``).

Two tables:

- ``links``       -- one row per short code, with a click counter.
- ``click_events`` -- one row per redirect, so analytics can grow
  later (clicks per day, last clicked, ...) without changing the
  links table. The counter on ``links`` is kept in sync in the same
  transaction so reading stats stays a single-row lookup.

The database path comes from the ``URL_SHORTENER_DB_PATH``
environment variable and defaults to ``urls.db`` in the current
working directory. Tests pass a temporary path instead.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator, Optional

DEFAULT_DB_PATH = "urls.db"
DB_PATH_ENV_VAR = "URL_SHORTENER_DB_PATH"


def get_db_path(db_path: Optional[str] = None) -> str:
    """Resolve the DB path: explicit argument > env var > default."""
    return db_path or os.environ.get(DB_PATH_ENV_VAR) or DEFAULT_DB_PATH


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


@contextmanager
def _connect(db_path: str) -> Iterator[sqlite3.Connection]:
    parent = Path(db_path).expanduser().parent
    if str(parent) not in ("", "."):
        parent.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(db_path)
    connection.row_factory = sqlite3.Row
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def init_db(db_path: str) -> None:
    """Create the tables if they do not exist yet."""
    with _connect(db_path) as connection:
        connection.executescript(
            """
            CREATE TABLE IF NOT EXISTS links (
                id           INTEGER PRIMARY KEY AUTOINCREMENT,
                code         TEXT NOT NULL UNIQUE,
                original_url TEXT NOT NULL,
                clicks       INTEGER NOT NULL DEFAULT 0,
                created_at   TEXT NOT NULL,
                expires_at   TEXT
            );

            CREATE TABLE IF NOT EXISTS click_events (
                id         INTEGER PRIMARY KEY AUTOINCREMENT,
                code       TEXT NOT NULL REFERENCES links(code),
                clicked_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_click_events_code
                ON click_events(code);
            """
        )


def create_link(
    db_path: str,
    code: str,
    original_url: str,
    created_at: datetime,
    expires_at: Optional[datetime],
) -> dict:
    """Insert a new link and return it as a dict.

    Raises ``sqlite3.IntegrityError`` if ``code`` is already taken --
    the caller decides whether that means "retry with a new random
    code" or "409 Conflict for a custom alias".
    """
    with _connect(db_path) as connection:
        connection.execute(
            """
            INSERT INTO links (code, original_url, clicks, created_at, expires_at)
            VALUES (?, ?, 0, ?, ?)
            """,
            (
                code,
                original_url,
                created_at.isoformat(),
                expires_at.isoformat() if expires_at else None,
            ),
        )
    link = get_link(db_path, code)
    assert link is not None  # we just inserted it
    return link


def get_link(db_path: str, code: str) -> Optional[dict]:
    """Return the link row for ``code`` as a dict, or None."""
    with _connect(db_path) as connection:
        row = connection.execute(
            "SELECT code, original_url, clicks, created_at, expires_at "
            "FROM links WHERE code = ?",
            (code,),
        ).fetchone()
    return dict(row) if row is not None else None


def record_click(db_path: str, code: str, clicked_at: Optional[datetime] = None) -> None:
    """Increment the click counter and log a click event, atomically."""
    clicked_at = clicked_at or utc_now()
    with _connect(db_path) as connection:
        connection.execute(
            "UPDATE links SET clicks = clicks + 1 WHERE code = ?", (code,)
        )
        connection.execute(
            "INSERT INTO click_events (code, clicked_at) VALUES (?, ?)",
            (code, clicked_at.isoformat()),
        )


def last_clicked_at(db_path: str, code: str) -> Optional[str]:
    """ISO timestamp of the most recent click, or None if never clicked."""
    with _connect(db_path) as connection:
        row = connection.execute(
            "SELECT MAX(clicked_at) AS last_clicked FROM click_events WHERE code = ?",
            (code,),
        ).fetchone()
    return row["last_clicked"] if row is not None else None
