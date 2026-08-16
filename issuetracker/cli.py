"""Command line interface for the local issue tracker."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Optional, Sequence

import click
from rich.console import Console
from rich.markdown import Markdown
from rich.table import Table

from . import db, repository as repo
from .constants import CLOSED_STATUSES, STATUSES
from .markdown_render import issue_to_markdown
from .models import Issue

console = Console()
err_console = Console(stderr=True)


def _fail(message: str) -> "click.exceptions.Exit":
    err_console.print(f"[bold red]Error:[/bold red] {message}")
    sys.exit(1)


def _get_conn():
    try:
        return db.require_store()
    except db.StoreNotFoundError as e:
        _fail(str(e))


def _resolve_text(value: Optional[str], file: Optional[str], prompt_template: str = "") -> str:
    """Resolve body text from an inline value, a file (`-` = stdin), or $EDITOR."""
    if value is not None:
        return value
    if file is not None:
        if file == "-":
            return sys.stdin.read()
        return Path(file).read_text()
    if not sys.stdin.isatty():
        return sys.stdin.read()
    edited = click.edit(prompt_template)
    return edited or ""


STATUS_COLORS = {
    "Open": "green",
    "Proposed for Closure": "yellow",
    "Closed": "bright_black",
    "WontFix": "bright_black",
    "Postponed": "cyan",
}


def _status_style(status: str) -> str:
    return STATUS_COLORS.get(status, "white")


@click.group()
@click.version_option()
def cli():
    """itrack: a local, sqlite-backed issue tracker with a CLI and web UI."""


@cli.command()
@click.option("--path", "target", default=None, type=click.Path(), help="Directory to init in (default: cwd).")
def init(target: Optional[str]):
    """Create a new .issues store in the current (or given) directory."""
    target_path = Path(target).resolve() if target else None
    try:
        db_path = db.init_store(target_path)
    except FileExistsError as e:
        _fail(str(e))
        return
    console.print(f"[green]Initialized issue store at[/green] {db_path}")


@cli.command()
@click.option("--title", required=True, help="Issue title.")
@click.option("--topic", default="", help="One-line topic/summary.")
@click.option("--tag", "tags", multiple=True, help="Tag to attach (repeatable).")
@click.option("--status", default="Open", type=click.Choice(STATUSES), help="Initial status.")
@click.option("--description", default=None, help="Description text (Markdown).")
@click.option("--description-file", default=None, help="Read description from file ('-' for stdin).")
def create(title, topic, tags, status, description, description_file):
    """Create a new issue."""
    conn = _get_conn()
    description_text = _resolve_text(
        description, description_file, prompt_template="\n# Write the issue description as Markdown.\n"
    )
    try:
        issue_id = repo.create_issue(
            conn, title=title, topic=topic, description=description_text, tags=tags, status=status
        )
    except repo.ValidationError as e:
        _fail(str(e))
        return
    console.print(f"[green]Created issue[/green] #{issue_id}")


def _print_issue_table(issues: Sequence[Issue]):
    table = Table(show_header=True, header_style="bold")
    table.add_column("ID", justify="right")
    table.add_column("Title")
    table.add_column("Topic")
    table.add_column("Status")
    table.add_column("Tags")
    table.add_column("Updated")
    for issue in issues:
        table.add_row(
            f"#{issue.id}",
            issue.title,
            issue.topic,
            f"[{_status_style(issue.status)}]{issue.status}[/{_status_style(issue.status)}]",
            ", ".join(issue.tags),
            issue.updated_at,
        )
    console.print(table)


@cli.command(name="list")
@click.option("--status", "statuses", multiple=True, type=click.Choice(STATUSES), help="Filter by status (repeatable).")
@click.option("--tag", "tags", multiple=True, help="Filter by tag (repeatable).")
@click.option("--search", default=None, help="Search title/topic/description.")
@click.option("--all", "show_all", is_flag=True, help="Include Closed/WontFix issues (hidden by default).")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON.")
def list_cmd(statuses, tags, search, show_all, as_json):
    """List issues, optionally filtered."""
    conn = _get_conn()
    effective_statuses = list(statuses)
    if not effective_statuses and not show_all:
        effective_statuses = [s for s in STATUSES if s not in CLOSED_STATUSES]

    issues = repo.list_issues(conn, statuses=effective_statuses or None, tags=tags or None, search=search)

    if as_json:
        console.print_json(json.dumps([_issue_summary(i) for i in issues]))
        return

    if not issues:
        console.print("[dim]No issues found.[/dim]")
        return
    _print_issue_table(issues)


def _issue_summary(issue: Issue) -> dict:
    return {
        "id": issue.id,
        "title": issue.title,
        "topic": issue.topic,
        "status": issue.status,
        "tags": issue.tags,
        "created_at": issue.created_at,
        "updated_at": issue.updated_at,
    }


def _issue_full(issue: Issue) -> dict:
    d = _issue_summary(issue)
    d["description"] = issue.description
    d["updates"] = [
        {"id": u.id, "title": u.title, "body": u.body, "created_at": u.created_at}
        for u in issue.updates
    ]
    d["status_history"] = [
        {"old_status": h.old_status, "new_status": h.new_status, "changed_at": h.changed_at}
        for h in issue.status_history
    ]
    return d


@cli.command()
@click.argument("issue_id", type=int)
@click.option("--markdown", "-m", "as_markdown", is_flag=True, help="Print as a raw Markdown document.")
@click.option("--json", "as_json", is_flag=True, help="Output as JSON.")
def show(issue_id, as_markdown, as_json):
    """Show a single issue in full."""
    conn = _get_conn()
    issue = repo.get_issue(conn, issue_id)
    if issue is None:
        _fail(f"No such issue: #{issue_id}")
        return

    if as_json:
        console.print_json(json.dumps(_issue_full(issue)))
        return

    md_text = issue_to_markdown(issue)
    if as_markdown:
        print(md_text)
        return

    console.print(Markdown(md_text))


@cli.command()
@click.argument("issue_id", type=int)
@click.option("--title", default=None, help="New title.")
@click.option("--topic", default=None, help="New topic.")
@click.option("--description", default=None, help="New description text (Markdown).")
@click.option("--description-file", default=None, help="Read new description from file ('-' for stdin).")
@click.option("--tag", "tags", multiple=True, help="Replace tags with this set (repeatable). Omit to leave tags unchanged.")
def edit(issue_id, title, topic, description, description_file, tags):
    """Edit an issue's fields. Only given fields are changed."""
    conn = _get_conn()
    if repo.get_issue(conn, issue_id) is None:
        _fail(f"No such issue: #{issue_id}")
        return

    description_text = description
    if description_file is not None:
        description_text = _resolve_text(None, description_file)

    try:
        repo.update_issue(
            conn,
            issue_id,
            title=title,
            topic=topic,
            description=description_text,
            tags=list(tags) if tags else None,
        )
    except repo.ValidationError as e:
        _fail(str(e))
        return
    console.print(f"[green]Updated issue[/green] #{issue_id}")


@cli.command(name="status")
@click.argument("issue_id", type=int)
@click.argument("new_status", type=click.Choice(STATUSES))
def set_status(issue_id, new_status):
    """Change an issue's status (timestamped in its history)."""
    conn = _get_conn()
    try:
        repo.change_status(conn, issue_id, new_status)
    except repo.ValidationError as e:
        _fail(str(e))
        return
    console.print(f"[green]#{issue_id}[/green] -> [{_status_style(new_status)}]{new_status}[/{_status_style(new_status)}]")


@cli.command()
@click.argument("issue_id", type=int)
@click.option("--title", required=True, help="Update title.")
@click.option("--body", default=None, help="Update body text (Markdown).")
@click.option("--body-file", default=None, help="Read update body from file ('-' for stdin).")
def comment(issue_id, title, body, body_file):
    """Add a timestamped update/comment to an issue."""
    conn = _get_conn()
    body_text = _resolve_text(body, body_file, prompt_template="\n# Write the update as Markdown.\n")
    try:
        update_id = repo.add_update(conn, issue_id, title=title, body=body_text)
    except repo.ValidationError as e:
        _fail(str(e))
        return
    console.print(f"[green]Added update[/green] #{update_id} [green]to issue[/green] #{issue_id}")


@cli.group()
def tag():
    """Manage tags on an issue."""


@tag.command(name="add")
@click.argument("issue_id", type=int)
@click.argument("tag_name")
def tag_add(issue_id, tag_name):
    """Add a tag to an issue (creating the tag if needed)."""
    conn = _get_conn()
    if repo.get_issue(conn, issue_id) is None:
        _fail(f"No such issue: #{issue_id}")
        return
    repo.add_tag(conn, issue_id, tag_name)
    console.print(f"[green]Tagged[/green] #{issue_id} [green]with[/green] {tag_name}")


@tag.command(name="remove")
@click.argument("issue_id", type=int)
@click.argument("tag_name")
def tag_remove(issue_id, tag_name):
    """Remove a tag from an issue."""
    conn = _get_conn()
    if repo.get_issue(conn, issue_id) is None:
        _fail(f"No such issue: #{issue_id}")
        return
    repo.remove_tag(conn, issue_id, tag_name)
    console.print(f"[green]Removed tag[/green] {tag_name} [green]from[/green] #{issue_id}")


@cli.command(name="tags")
def tags_cmd():
    """List all known tags."""
    conn = _get_conn()
    for t in repo.list_tags(conn):
        console.print(t)


@cli.command()
@click.argument("issue_id", type=int)
@click.option("--yes", is_flag=True, help="Skip confirmation.")
def delete(issue_id, yes):
    """Permanently delete an issue."""
    conn = _get_conn()
    if repo.get_issue(conn, issue_id) is None:
        _fail(f"No such issue: #{issue_id}")
        return
    if not yes and not click.confirm(f"Delete issue #{issue_id}? This cannot be undone."):
        console.print("Aborted.")
        return
    repo.delete_issue(conn, issue_id)
    console.print(f"[green]Deleted issue[/green] #{issue_id}")


@cli.command()
@click.option("--host", default="127.0.0.1", help="Host to bind.")
@click.option("--port", default=5000, type=int, help="Port to bind.")
@click.option("--debug", is_flag=True, help="Run Flask in debug/reload mode.")
def web(host, port, debug):
    """Launch the web UI."""
    try:
        db_path = db.find_store()
        if db_path is None:
            raise db.StoreNotFoundError(
                "No issue store found. Run `itrack init` in your project directory first."
            )
    except db.StoreNotFoundError as e:
        _fail(str(e))
        return

    from .web.app import create_app

    app = create_app(db_path)
    console.print(f"[green]Serving issue tracker for[/green] {db_path.parent.parent} [green]at[/green] http://{host}:{port}")
    app.run(host=host, port=port, debug=debug)


if __name__ == "__main__":
    cli()
