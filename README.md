# itrack

A local, sqlite-backed issue tracker for a single project. It's driven
primarily from the command line (built for scripting and for AI agents to
use), with a small GitLab-styled web UI for humans to browse and edit.

Each issue has a title, tags, a one-line topic, a status, a Markdown
description, and a timestamped list of updates. Every status change is
recorded with a timestamp in the issue's history.

## Install

```bash
python3 -m venv .venv
.venv/bin/pip install -e .
.venv/bin/itrack --help
```

This installs the `itrack` command into `.venv/bin`. Activate the venv
(`source .venv/bin/activate`) or reference the binary directly.

## Storage model

Like git, `itrack` locates its store by walking up from the current
directory looking for a `.issues/issues.db` file. Run `itrack init` once
per project:

```bash
cd ~/code/my-project
itrack init
```

Any `itrack` command run from that directory (or a subdirectory of it)
will operate on that store. Override the lookup with `ITRACK_DB=/path/to/issues.db`.

## CLI usage

```bash
# Create an issue
itrack create --title "Login fails on SSO" \
  --topic "Redirect loop after IdP callback" \
  --tag Bug \
  --description "## Repro\n1. Log in\n2. Get redirected forever"

# ... or omit --description/--description-file to write it in $EDITOR

# List issues (defaults to hiding Closed/WontFix)
itrack list
itrack list --status Open --tag Bug
itrack list --all
itrack list --search "SSO"

# Show one issue (rendered in the terminal, as raw Markdown, or as JSON)
itrack show 1
itrack show 1 --markdown
itrack show 1 --json

# Edit fields
itrack edit 1 --topic "New one-liner" --tag Bug --tag regression

# Change status (timestamped automatically)
itrack status 1 "Proposed for Closure"

# Add a timestamped update/comment
itrack comment 1 --title "Root-caused" --body "It was a **race condition**."

# Tags
itrack tag add 1 needs-design
itrack tag remove 1 needs-design
itrack tags

# Delete
itrack delete 1

# Web UI
itrack web --port 5000
```

Valid statuses: `Open`, `Proposed for Closure`, `Closed`, `WontFix`, `Postponed`.
Any tag name is allowed; `Bug`, `Question`, `Enhancement` are seeded by default.

Any option that accepts body/description text also accepts `--description-file PATH`
(or `--body-file PATH` for comments), where `PATH` can be `-` to read from stdin.

## Web UI

`itrack web` serves a small Flask app (GitLab issue-board inspired) on the
same store the CLI uses: filterable issue list, issue detail with a Markdown-
rendered description and update timeline, inline status/tag editing, and a
create/edit form. It's a development server — fine for local, single-user
use; not meant to be exposed publicly.

## Data model

SQLite tables: `issues`, `tags`, `issue_tags`, `updates`, `status_history`.
See `issuetracker/db.py` for the schema.

## Using itrack as an agent skill

If your AI coding tool supports the "skills" convention (a directory with a
`SKILL.md` that gets loaded into the agent's context on demand), you can
package `itrack` as one so an agent knows how to drive it without
rediscovering the CLI from scratch each session.

Create a `SKILL.md` and put it in whatever skills directory your tooling
looks in — typically a user-wide location for a skill you want available in
every project, or a `skills` folder inside a specific repo for one scoped
to that project. Give the file YAML frontmatter with a `name` and a
`description` (the agent uses the description to decide when the skill is
relevant), followed by usage instructions in Markdown:

```markdown
---
name: itrack
description: Manage this project's local issue tracker via the `itrack`
  CLI — create, list, filter, comment on, retag, and change the status of
  issues. Use whenever asked to log a bug, check open issues, update an
  issue's status, or otherwise work with the local issue tracker.
---

# itrack

`itrack` is driven entirely from the command line; see `itrack --help` and
`itrack <command> --help` for full flag docs.

## Finding the store

Like git, `itrack` walks up from the current directory looking for
`.issues/issues.db`. If no store is found, ask before running `itrack
init` — it adds a new, uncommitted directory to the project.

## Command reference

itrack create --title T [--topic T] [--tag T]... [--description TEXT | --description-file F]
itrack list [--status S]... [--tag T]... [--search STR] [--all] [--json]
itrack show ID [--markdown | --json]
itrack edit ID [--title T] [--topic T] [--description TEXT|--description-file F] [--tag T]...
itrack status ID "New Status"
itrack comment ID --title T [--body TEXT | --body-file F]
itrack tag add|remove ID TAG_NAME
itrack delete ID [--yes]

Valid statuses (quote the multi-word ones): Open, Proposed for Closure,
Closed, WontFix, Postponed.

## Gotchas

- `list` hides `Closed`/`WontFix` by default; pass `--all` or an explicit
  `--status` to see everything.
- Prefer `--json` on `list`/`show` over parsing the table output.
- `edit --tag` replaces the whole tag set rather than adding to it; use
  `tag add`/`tag remove` for incremental changes.
- Write multi-line Markdown to a file and pass it via
  `--description-file`/`--body-file` (or `-` for stdin) rather than
  inlining it as a shell argument, to avoid quoting issues with embedded
  newlines.
```

Keep the skill focused on what an agent needs to act correctly — the
command surface, how the store is located, and any non-obvious behavior —
rather than duplicating this whole README.
