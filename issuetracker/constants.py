"""Shared constants for statuses and default tags."""

STATUS_OPEN = "Open"
STATUS_PROPOSED_FOR_CLOSURE = "Proposed for Closure"
STATUS_CLOSED = "Closed"
STATUS_WONTFIX = "WontFix"
STATUS_POSTPONED = "Postponed"

STATUSES = [
    STATUS_OPEN,
    STATUS_PROPOSED_FOR_CLOSURE,
    STATUS_CLOSED,
    STATUS_WONTFIX,
    STATUS_POSTPONED,
]

# Statuses that count as "not actively open" for default list filtering.
CLOSED_STATUSES = {STATUS_CLOSED, STATUS_WONTFIX}

DEFAULT_TAGS = ["Bug", "Question", "Enhancement"]

# Directory name used to mark/locate a project's issue store, analogous to .git
STORE_DIRNAME = ".issues"
DB_FILENAME = "issues.db"
