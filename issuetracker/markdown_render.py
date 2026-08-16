"""Rendering an Issue as a Markdown document, and to HTML for the web UI."""

from __future__ import annotations

import markdown as md_lib

from .models import Issue

_MD_EXTENSIONS = ["fenced_code", "tables", "nl2br", "sane_lists"]


def render_html(text: str) -> str:
    """Render a markdown string to HTML (used by the web UI)."""
    if not text:
        return ""
    return md_lib.markdown(text, extensions=_MD_EXTENSIONS)


def issue_to_markdown(issue: Issue, include_history: bool = True) -> str:
    """Render a full issue (metadata, description, updates) as one Markdown document."""
    lines: list[str] = []
    lines.append(f"# #{issue.id} {issue.title}")
    lines.append("")
    lines.append(f"- **Status:** {issue.status}")
    if issue.topic:
        lines.append(f"- **Topic:** {issue.topic}")
    if issue.tags:
        lines.append(f"- **Tags:** {', '.join(issue.tags)}")
    lines.append(f"- **Created:** {issue.created_at}")
    lines.append(f"- **Updated:** {issue.updated_at}")
    lines.append("")

    if issue.description:
        lines.append("## Description")
        lines.append("")
        lines.append(issue.description)
        lines.append("")

    if issue.updates:
        lines.append("## Updates")
        lines.append("")
        for u in issue.updates:
            lines.append(f"### {u.title} ({u.created_at})")
            lines.append("")
            if u.body:
                lines.append(u.body)
                lines.append("")

    if include_history and issue.status_history:
        lines.append("## Status history")
        lines.append("")
        for h in issue.status_history:
            origin = h.old_status or "(created)"
            lines.append(f"- {h.changed_at}: {origin} → {h.new_status}")
        lines.append("")

    return "\n".join(lines).rstrip() + "\n"
