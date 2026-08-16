"""Dataclasses representing rows read back out of the store."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import List


@dataclass
class Update:
    id: int
    issue_id: int
    title: str
    body: str
    created_at: str


@dataclass
class StatusChange:
    id: int
    issue_id: int
    old_status: str | None
    new_status: str
    changed_at: str


@dataclass
class Issue:
    id: int
    title: str
    topic: str
    status: str
    description: str
    created_at: str
    updated_at: str
    tags: List[str] = field(default_factory=list)
    updates: List[Update] = field(default_factory=list)
    status_history: List[StatusChange] = field(default_factory=list)
