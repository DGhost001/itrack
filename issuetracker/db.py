"""SQLite connection management, schema, and store discovery.

The store is located the way git locates .git: starting at the current
working directory (or an explicit path) and walking up the directory tree
looking for a `.issues/issues.db` file.
"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Optional

from .constants import DB_FILENAME, DEFAULT_TAGS, STORE_DIRNAME

SCHEMA = """
CREATE TABLE IF NOT EXISTS issues (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    title TEXT NOT NULL,
    topic TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'Open',
    description TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE
);

CREATE TABLE IF NOT EXISTS issue_tags (
    issue_id INTEGER NOT NULL REFERENCES issues(id) ON DELETE CASCADE,
    tag_id INTEGER NOT NULL REFERENCES tags(id) ON DELETE CASCADE,
    PRIMARY KEY (issue_id, tag_id)
);

CREATE TABLE IF NOT EXISTS status_history (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    issue_id INTEGER NOT NULL REFERENCES issues(id) ON DELETE CASCADE,
    old_status TEXT,
    new_status TEXT NOT NULL,
    changed_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS updates (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    issue_id INTEGER NOT NULL REFERENCES issues(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    body TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_issue_tags_issue ON issue_tags(issue_id);
CREATE INDEX IF NOT EXISTS idx_issue_tags_tag ON issue_tags(tag_id);
CREATE INDEX IF NOT EXISTS idx_status_history_issue ON status_history(issue_id);
CREATE INDEX IF NOT EXISTS idx_updates_issue ON updates(issue_id);
"""


class StoreNotFoundError(RuntimeError):
    """Raised when no .issues store can be located."""


def find_store(start: Optional[Path] = None) -> Optional[Path]:
    """Walk upward from `start` (default: cwd) looking for a .issues dir.

    Returns the path to the issues.db file if found, else None.
    """
    env_override = os.environ.get("ITRACK_DB")
    if env_override:
        p = Path(env_override).expanduser().resolve()
        return p if p.exists() else None

    current = (start or Path.cwd()).resolve()
    for candidate in [current, *current.parents]:
        db_path = candidate / STORE_DIRNAME / DB_FILENAME
        if db_path.exists():
            return db_path
    return None


def init_store(target: Optional[Path] = None) -> Path:
    """Create a new .issues store in `target` (default: cwd).

    Raises FileExistsError if a store already exists there.
    """
    base = (target or Path.cwd()).resolve()
    store_dir = base / STORE_DIRNAME
    db_path = store_dir / DB_FILENAME
    if db_path.exists():
        raise FileExistsError(f"An issue store already exists at {db_path}")

    store_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(SCHEMA)
        for tag in DEFAULT_TAGS:
            conn.execute(
                "INSERT OR IGNORE INTO tags (name) VALUES (?)", (tag,)
            )
        conn.commit()
    finally:
        conn.close()
    return db_path


def connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    return conn


def require_store(start: Optional[Path] = None) -> sqlite3.Connection:
    """Locate the store or raise StoreNotFoundError with a helpful message."""
    db_path = find_store(start)
    if db_path is None:
        raise StoreNotFoundError(
            "No issue store found. Run `itrack init` in your project "
            "directory first (or set ITRACK_DB to point at an issues.db)."
        )
    return connect(db_path)
