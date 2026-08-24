"""Rendering an Issue as a Markdown document, and to HTML for the web UI."""

from __future__ import annotations

import re
import xml.etree.ElementTree as etree

import markdown as md_lib
from markdown.extensions import Extension
from markdown.inlinepatterns import InlineProcessor
from markdown.treeprocessors import Treeprocessor

from .models import Issue

_MD_EXTENSIONS = ["fenced_code", "tables", "nl2br", "sane_lists"]

_TASK_RE = re.compile(r"^\[(x|X| *)\]\s+")
_CHECKBOX_CHECKED = "☑"  # ☑
_CHECKBOX_UNCHECKED = "☐"  # ☐

_ISSUE_REF_PATTERN = r"(?<!\w)#(\d+)\b"


class _TaskListTreeprocessor(Treeprocessor):
    """Turns leading `[ ]` / `[x]` in list items into static unicode checkboxes."""

    def run(self, root):
        for li in root.iter("li"):
            # Tight lists put the item's text directly on <li>; loose lists
            # (items separated by blank lines) wrap it in a child <p> instead,
            # leaving only whitespace on <li> itself.
            has_own_text = li.text and li.text.strip()
            container = li if has_own_text or not len(li) or li[0].tag != "p" else li[0]
            if not container.text:
                continue
            match = _TASK_RE.match(container.text)
            if not match:
                continue
            box = _CHECKBOX_CHECKED if match.group(1).lower() == "x" else _CHECKBOX_UNCHECKED
            container.text = f"{box} {container.text[match.end():]}"


class _TaskListExtension(Extension):
    def extendMarkdown(self, md):
        md.treeprocessors.register(_TaskListTreeprocessor(md), "tasklist", 5)


_TASK_LIST_EXTENSION = _TaskListExtension()


class _IssueRefInlineProcessor(InlineProcessor):
    """Turns '#123' references into links to that issue's detail page."""

    def handleMatch(self, m, data):
        issue_id = m.group(1)
        el = etree.Element("a")
        el.set("href", f"/issues/{issue_id}")
        el.set("class", "issue-ref")
        el.text = f"#{issue_id}"
        return el, m.start(0), m.end(0)


class _IssueRefExtension(Extension):
    def extendMarkdown(self, md):
        md.inlinePatterns.register(
            _IssueRefInlineProcessor(_ISSUE_REF_PATTERN, md), "issueref", 175
        )


_ISSUE_REF_EXTENSION = _IssueRefExtension()


def render_html(text: str) -> str:
    """Render a markdown string to HTML (used by the web UI)."""
    if not text:
        return ""
    return md_lib.markdown(
        text, extensions=[*_MD_EXTENSIONS, _TASK_LIST_EXTENSION, _ISSUE_REF_EXTENSION]
    )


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
