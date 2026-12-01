#!/usr/bin/env python3
"""Check the exact PR diff without GitHub API calls."""

import argparse
from datetime import date
import re
import subprocess
import sys


INDEX = "Claude/README.md"
PREFIX = "Claude/log/"
FILENAME = re.compile(r"(\d{4}-\d{2}-\d{2})-[a-z0-9]+(?:-[a-z0-9]+)*\.md")


def _git(*args):
    return subprocess.check_output(["git", *args])


def _commit(ref):
    return _git("rev-parse", "--verify", "--end-of-options", ref + "^{commit}").decode().strip()


def _archive(index):
    header, separator, body = index.partition(b"\n\n")
    if not separator or not header.startswith(b"# "):
        raise ValueError("unrecognized change-log index heading")
    if body.startswith(b"> "):
        callout, separator, body = body.partition(b"\n\n")
        if not separator or any(not row.startswith(b"> ") for row in callout.splitlines()):
            raise ValueError("unrecognized change-log index block")
    return header, body


def validate(base, head, *, allow_index_edit=False):
    base, head = _commit(base), _commit(head)
    common = _git("merge-base", base, head).decode().strip()
    changes = _git("diff", "--name-status", "-z", "--no-renames", common, head, "--").rstrip(b"\0")
    fields = changes.decode("utf-8", errors="surrogateescape").split("\0") if changes else []
    paths = dict(zip(fields[1::2], fields[::2]))
    if INDEX in paths:
        if not allow_index_edit or paths[INDEX] != "M":
            raise ValueError("Claude/README.md is an index; add a separate log file")
        if _archive(_git("show", f"{common}:{INDEX}")) != _archive(_git("show", f"{head}:{INDEX}")):
            raise ValueError("the existing Claude/README.md archive must stay byte-identical")
    logs = [(p, status) for p, status in paths.items() if p.startswith(PREFIX)]
    if len(logs) != 1 or logs[0][1] != "A":
        raise ValueError("add exactly one new Claude/log change note")
    path = logs[0][0]
    m = FILENAME.fullmatch(path.removeprefix(PREFIX))
    if m is None:
        raise ValueError("use Claude/log/YYYY-MM-DD-short-name.md")
    try:
        date.fromisoformat(m.group(1))
    except ValueError as exc:
        raise ValueError("use a real date in the change-note filename") from exc
    mode = _git("ls-tree", head, "--", path).split(maxsplit=1)
    if not mode or mode[0] != b"100644" or not _git("show", f"{head}:{path}").strip():
        raise ValueError("the note must be a non-empty, regular Markdown file")
    return path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("base", help="base branch or commit")
    parser.add_argument("head", help="PR head branch or commit")
    parser.add_argument("--allow-index-edit", action="store_true", help="allow only an explicitly reviewed index callout edit")
    args = parser.parse_args()
    try:
        print(validate(args.base, args.head, allow_index_edit=args.allow_index_edit))
    except (ValueError, subprocess.CalledProcessError) as exc:
        print(f"Change-note check failed: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
