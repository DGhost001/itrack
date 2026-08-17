"""CRUD operations against an issue store connection.

All functions take a sqlite3.Connection as their first argument so callers
(CLI, web app) share the same connection lifecycle handling.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime, timezone
from typing import Iterable, List, Optional, Sequence

from .constants import STATUSES
from .models import Issue, StatusChange, Update


class ValidationError(ValueError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _validate_status(status: str) -> None:
    if status not in STATUSES:
        raise ValidationError(
            f"Unknown status {status!r}. Valid statuses: {', '.join(STATUSES)}"
        )


def list_tags(conn: sqlite3.Connection) -> List[str]:
    rows = conn.execute("SELECT name FROM tags ORDER BY name COLLATE NOCASE").fetchall()
    return [r["name"] for r in rows]


def list_tags_for_topic(conn: sqlite3.Connection, topic: str) -> List[str]:
    """Tags that are actually assigned to at least one issue in `topic`."""
    rows = conn.execute(
        """
        SELECT DISTINCT t.name FROM tags t
        JOIN issue_tags it ON it.tag_id = t.id
        JOIN issues i ON i.id = it.issue_id
        WHERE i.topic = ? COLLATE NOCASE
        ORDER BY t.name COLLATE NOCASE
        """,
        (topic,),
    ).fetchall()
    return [r["name"] for r in rows]


def list_topics(conn: sqlite3.Connection) -> List[str]:
    rows = conn.execute(
        """
        SELECT DISTINCT topic FROM issues
        WHERE topic IS NOT NULL AND topic != ''
        ORDER BY topic COLLATE NOCASE
        """
    ).fetchall()
    return [r["topic"] for r in rows]


def _get_or_create_tag(conn: sqlite3.Connection, name: str) -> int:
    name = name.strip()
    row = conn.execute(
        "SELECT id FROM tags WHERE name = ? COLLATE NOCASE", (name,)
    ).fetchone()
    if row:
        return row["id"]
    cur = conn.execute("INSERT INTO tags (name) VALUES (?)", (name,))
    return cur.lastrowid


def _set_issue_tags(conn: sqlite3.Connection, issue_id: int, tags: Iterable[str]) -> None:
    conn.execute("DELETE FROM issue_tags WHERE issue_id = ?", (issue_id,))
    for tag in tags:
        tag_id = _get_or_create_tag(conn, tag)
        conn.execute(
            "INSERT OR IGNORE INTO issue_tags (issue_id, tag_id) VALUES (?, ?)",
            (issue_id, tag_id),
        )


def add_tag(conn: sqlite3.Connection, issue_id: int, tag: str) -> None:
    tag_id = _get_or_create_tag(conn, tag)
    conn.execute(
        "INSERT OR IGNORE INTO issue_tags (issue_id, tag_id) VALUES (?, ?)",
        (issue_id, tag_id),
    )
    conn.commit()


def remove_tag(conn: sqlite3.Connection, issue_id: int, tag: str) -> None:
    conn.execute(
        """
        DELETE FROM issue_tags
        WHERE issue_id = ?
          AND tag_id = (SELECT id FROM tags WHERE name = ? COLLATE NOCASE)
        """,
        (issue_id, tag),
    )
    conn.commit()


def create_issue(
    conn: sqlite3.Connection,
    title: str,
    topic: str = "",
    description: str = "",
    tags: Optional[Sequence[str]] = None,
    status: str = "Open",
) -> int:
    if not title.strip():
        raise ValidationError("Title must not be empty")
    _validate_status(status)
    now = _now()
    cur = conn.execute(
        """
        INSERT INTO issues (title, topic, status, description, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (title.strip(), topic.strip(), status, description, now, now),
    )
    issue_id = cur.lastrowid
    conn.execute(
        "INSERT INTO status_history (issue_id, old_status, new_status, changed_at) "
        "VALUES (?, NULL, ?, ?)",
        (issue_id, status, now),
    )
    if tags:
        _set_issue_tags(conn, issue_id, tags)
    conn.commit()
    return issue_id


def _row_to_issue(conn: sqlite3.Connection, row: sqlite3.Row) -> Issue:
    issue = Issue(
        id=row["id"],
        title=row["title"],
        topic=row["topic"],
        status=row["status"],
        description=row["description"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
    )
    tag_rows = conn.execute(
        """
        SELECT t.name FROM tags t
        JOIN issue_tags it ON it.tag_id = t.id
        WHERE it.issue_id = ?
        ORDER BY t.name COLLATE NOCASE
        """,
        (issue.id,),
    ).fetchall()
    issue.tags = [r["name"] for r in tag_rows]

    update_rows = conn.execute(
        "SELECT * FROM updates WHERE issue_id = ? ORDER BY created_at ASC, id ASC",
        (issue.id,),
    ).fetchall()
    issue.updates = [
        Update(
            id=r["id"],
            issue_id=r["issue_id"],
            title=r["title"],
            body=r["body"],
            created_at=r["created_at"],
        )
        for r in update_rows
    ]

    history_rows = conn.execute(
        "SELECT * FROM status_history WHERE issue_id = ? ORDER BY changed_at ASC, id ASC",
        (issue.id,),
    ).fetchall()
    issue.status_history = [
        StatusChange(
            id=r["id"],
            issue_id=r["issue_id"],
            old_status=r["old_status"],
            new_status=r["new_status"],
            changed_at=r["changed_at"],
        )
        for r in history_rows
    ]
    return issue


def get_issue(conn: sqlite3.Connection, issue_id: int) -> Optional[Issue]:
    row = conn.execute("SELECT * FROM issues WHERE id = ?", (issue_id,)).fetchone()
    if row is None:
        return None
    return _row_to_issue(conn, row)


def list_issues(
    conn: sqlite3.Connection,
    statuses: Optional[Sequence[str]] = None,
    tags: Optional[Sequence[str]] = None,
    topic: Optional[str] = None,
    search: Optional[str] = None,
    include_full: bool = False,
) -> List[Issue]:
    query = "SELECT DISTINCT i.* FROM issues i"
    joins = []
    where = []
    params: list = []

    if tags:
        joins.append("JOIN issue_tags it ON it.issue_id = i.id")
        joins.append("JOIN tags t ON t.id = it.tag_id")
        placeholders = ",".join("?" for _ in tags)
        where.append(f"t.name COLLATE NOCASE IN ({placeholders})")
        params.extend(tags)

    if statuses:
        placeholders = ",".join("?" for _ in statuses)
        where.append(f"i.status IN ({placeholders})")
        params.extend(statuses)

    if topic:
        where.append("i.topic = ? COLLATE NOCASE")
        params.append(topic)

    if search:
        where.append("(i.title LIKE ? OR i.topic LIKE ? OR i.description LIKE ?)")
        like = f"%{search}%"
        params.extend([like, like, like])

    if joins:
        query += " " + " ".join(joins)
    if where:
        query += " WHERE " + " AND ".join(where)
    query += " ORDER BY i.id DESC"

    rows = conn.execute(query, params).fetchall()
    if include_full:
        return [_row_to_issue(conn, r) for r in rows]

    # Lightweight path: still attach tags (cheap, needed for list display).
    issues = []
    for row in rows:
        issue = Issue(
            id=row["id"],
            title=row["title"],
            topic=row["topic"],
            status=row["status"],
            description=row["description"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )
        tag_rows = conn.execute(
            """
            SELECT t.name FROM tags t
            JOIN issue_tags it ON it.tag_id = t.id
            WHERE it.issue_id = ?
            ORDER BY t.name COLLATE NOCASE
            """,
            (issue.id,),
        ).fetchall()
        issue.tags = [r["name"] for r in tag_rows]
        issues.append(issue)
    return issues


def update_issue(
    conn: sqlite3.Connection,
    issue_id: int,
    title: Optional[str] = None,
    topic: Optional[str] = None,
    description: Optional[str] = None,
    tags: Optional[Sequence[str]] = None,
) -> None:
    row = conn.execute("SELECT id FROM issues WHERE id = ?", (issue_id,)).fetchone()
    if row is None:
        raise ValidationError(f"No such issue: {issue_id}")

    fields = []
    params: list = []
    if title is not None:
        if not title.strip():
            raise ValidationError("Title must not be empty")
        fields.append("title = ?")
        params.append(title.strip())
    if topic is not None:
        fields.append("topic = ?")
        params.append(topic.strip())
    if description is not None:
        fields.append("description = ?")
        params.append(description)

    if fields:
        fields.append("updated_at = ?")
        params.append(_now())
        params.append(issue_id)
        conn.execute(f"UPDATE issues SET {', '.join(fields)} WHERE id = ?", params)

    if tags is not None:
        _set_issue_tags(conn, issue_id, tags)

    conn.commit()


def change_status(conn: sqlite3.Connection, issue_id: int, new_status: str) -> None:
    _validate_status(new_status)
    row = conn.execute("SELECT status FROM issues WHERE id = ?", (issue_id,)).fetchone()
    if row is None:
        raise ValidationError(f"No such issue: {issue_id}")
    old_status = row["status"]
    if old_status == new_status:
        return
    now = _now()
    conn.execute(
        "UPDATE issues SET status = ?, updated_at = ? WHERE id = ?",
        (new_status, now, issue_id),
    )
    conn.execute(
        "INSERT INTO status_history (issue_id, old_status, new_status, changed_at) "
        "VALUES (?, ?, ?, ?)",
        (issue_id, old_status, new_status, now),
    )
    conn.commit()


def add_update(conn: sqlite3.Connection, issue_id: int, title: str, body: str = "") -> int:
    if not title.strip():
        raise ValidationError("Update title must not be empty")
    row = conn.execute("SELECT id FROM issues WHERE id = ?", (issue_id,)).fetchone()
    if row is None:
        raise ValidationError(f"No such issue: {issue_id}")
    now = _now()
    cur = conn.execute(
        "INSERT INTO updates (issue_id, title, body, created_at) VALUES (?, ?, ?, ?)",
        (issue_id, title.strip(), body, now),
    )
    conn.execute("UPDATE issues SET updated_at = ? WHERE id = ?", (now, issue_id))
    conn.commit()
    return cur.lastrowid


def delete_issue(conn: sqlite3.Connection, issue_id: int) -> None:
    conn.execute("DELETE FROM issues WHERE id = ?", (issue_id,))
    conn.commit()
