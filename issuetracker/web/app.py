"""Flask web UI for the issue tracker, styled loosely after GitLab's issue board."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from flask import Flask, g, redirect, render_template, request, url_for

from .. import db as db_module
from .. import repository as repo
from ..constants import CLOSED_STATUSES, DEFAULT_TAGS, STATUSES
from ..markdown_render import render_html


_ISSUE_REF_RE = re.compile(r"^#(\d+)$")


def _tag_style(name: str) -> str:
    """Deterministic background/text color for a tag, derived from its name."""
    digest = hashlib.md5(name.strip().lower().encode("utf-8")).hexdigest()
    hue = int(digest[:8], 16) % 360
    return f"background-color: hsl({hue}, 65%, 90%); color: hsl({hue}, 55%, 28%);"


def create_app(db_path: Path) -> Flask:
    app = Flask(__name__)
    app.config["ISSUES_DB_PATH"] = db_path

    @app.template_filter("markdown")
    def markdown_filter(text):
        return render_html(text or "")

    @app.template_global("tag_style")
    def tag_style(name: str) -> str:
        return _tag_style(name)

    def get_conn():
        if "conn" not in g:
            g.conn = db_module.connect(app.config["ISSUES_DB_PATH"])
        return g.conn

    @app.teardown_appcontext
    def close_conn(exception=None):
        conn = g.pop("conn", None)
        if conn is not None:
            conn.close()

    @app.context_processor
    def inject_globals():
        return {
            "ALL_STATUSES": STATUSES,
            "ALL_TAGS": repo.list_tags(get_conn()),
            "ALL_TOPICS": repo.list_topics(get_conn()),
        }

    @app.route("/")
    def index():
        return redirect(url_for("issue_list"))

    @app.route("/issues")
    def issue_list():
        conn = get_conn()
        statuses = request.args.getlist("status")
        tags = request.args.getlist("tag")
        topic = request.args.get("topic") or None
        search = request.args.get("q") or None
        show_all = request.args.get("all") == "1"

        if search:
            ref_match = _ISSUE_REF_RE.match(search.strip())
            if ref_match and repo.get_issue(conn, int(ref_match.group(1))) is not None:
                return redirect(url_for("issue_detail", issue_id=int(ref_match.group(1))))

        effective_statuses = statuses
        if not effective_statuses and not show_all:
            effective_statuses = [s for s in STATUSES if s not in CLOSED_STATUSES]

        issues = repo.list_issues(
            conn,
            statuses=effective_statuses or None,
            tags=tags or None,
            topic=topic,
            search=search,
        )
        if topic:
            scoped_tags = set(repo.list_tags_for_topic(conn, topic))
            # Keep any already-active tag visible so it stays clickable to deselect,
            # even if it has no issues in this topic.
            filter_tags = [t for t in repo.list_tags(conn) if t in scoped_tags or t in tags]
        else:
            filter_tags = repo.list_tags(conn)
        return render_template(
            "issue_list.html",
            issues=issues,
            ALL_TAGS=filter_tags,
            active_statuses=set(statuses),
            active_tags=set(tags),
            active_topic=topic or "",
            search=search or "",
            show_all=show_all,
            is_open_tab=not statuses and not show_all,
            is_closed_tab=set(statuses) == {"Closed", "WontFix"},
            is_all_tab=show_all and not statuses,
        )

    @app.route("/issues/new", methods=["GET", "POST"])
    def issue_new():
        conn = get_conn()
        if request.method == "POST":
            title = request.form.get("title", "")
            topic = request.form.get("topic", "")
            description = request.form.get("description", "")
            status = request.form.get("status", "Open")
            tags = request.form.getlist("tags")
            try:
                issue_id = repo.create_issue(
                    conn, title=title, topic=topic, description=description,
                    tags=tags, status=status,
                )
            except repo.ValidationError as e:
                return render_template(
                    "issue_form.html", issue=None, error=str(e), form=request.form
                ), 400
            return redirect(url_for("issue_detail", issue_id=issue_id))
        return render_template("issue_form.html", issue=None, error=None, form=None)

    @app.route("/issues/<int:issue_id>")
    def issue_detail(issue_id):
        conn = get_conn()
        issue = repo.get_issue(conn, issue_id)
        if issue is None:
            return render_template("404.html", issue_id=issue_id), 404
        return render_template("issue_detail.html", issue=issue)

    @app.route("/issues/<int:issue_id>/edit", methods=["GET", "POST"])
    def issue_edit(issue_id):
        conn = get_conn()
        issue = repo.get_issue(conn, issue_id)
        if issue is None:
            return render_template("404.html", issue_id=issue_id), 404
        if request.method == "POST":
            title = request.form.get("title", "")
            topic = request.form.get("topic", "")
            description = request.form.get("description", "")
            tags = request.form.getlist("tags")
            try:
                repo.update_issue(
                    conn, issue_id, title=title, topic=topic,
                    description=description, tags=tags,
                )
            except repo.ValidationError as e:
                return render_template(
                    "issue_form.html", issue=issue, error=str(e), form=request.form
                ), 400
            return redirect(url_for("issue_detail", issue_id=issue_id))
        return render_template("issue_form.html", issue=issue, error=None, form=None)

    @app.route("/issues/<int:issue_id>/status", methods=["POST"])
    def issue_status(issue_id):
        conn = get_conn()
        new_status = request.form.get("status")
        try:
            repo.change_status(conn, issue_id, new_status)
        except repo.ValidationError:
            pass
        return redirect(url_for("issue_detail", issue_id=issue_id))

    @app.route("/issues/<int:issue_id>/comment", methods=["POST"])
    def issue_comment(issue_id):
        conn = get_conn()
        title = request.form.get("title", "")
        body = request.form.get("body", "")
        try:
            repo.add_update(conn, issue_id, title=title, body=body)
        except repo.ValidationError:
            pass
        return redirect(url_for("issue_detail", issue_id=issue_id))

    @app.route("/issues/<int:issue_id>/tags", methods=["POST"])
    def issue_tags(issue_id):
        conn = get_conn()
        action = request.form.get("action")
        tag_name = request.form.get("tag", "").strip()
        if tag_name:
            if action == "remove":
                repo.remove_tag(conn, issue_id, tag_name)
            else:
                repo.add_tag(conn, issue_id, tag_name)
        return redirect(url_for("issue_detail", issue_id=issue_id))

    @app.route("/issues/<int:issue_id>/delete", methods=["POST"])
    def issue_delete(issue_id):
        conn = get_conn()
        repo.delete_issue(conn, issue_id)
        return redirect(url_for("issue_list"))

    return app
