"""Decide whether a guarded import dry-run still proves the import code of HEAD.

Usage: cdb_import_code_unchanged.py <dry-run commit>
Exit 0: nothing the guarded import can execute or install changed since then.
Exit 1: something did, or it cannot be proved. The caller must repeat the dry-run.
"""
from __future__ import annotations

import ast
from pathlib import Path
import re
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ".github/workflows/cdb-staged-stats-import.yml"
ALWAYS = {WORKFLOW, ".github/cdb-staged-stats-request.json"}
SCRIPT = re.compile(r"\b([A-Za-z0-9_]+\.py)\b")


def _modules(path, tree, root):
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            base = node.module or ""
            if node.level:
                package = path.relative_to(root / "api").parent.parts if root / "api" in path.parents else ()
                package = package[:len(package) - node.level + 1]
                base = ".".join([*package, *([base] if base else [])])
            yield base
            yield from (f"{base}.{alias.name}" for alias in node.names)


def executed_files(root=ROOT):
    """Every repository file the workflow can run, following imports and script names."""
    todo = [root / "scripts" / name for name in SCRIPT.findall((root / WORKFLOW).read_text(encoding="utf-8"))]
    seen = set()
    while todo:
        path = todo.pop()
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for module in _modules(path, tree, root):
            parts = [part for part in module.split(".") if part]
            for size in range(1, len(parts) + 1):
                for base in (root / "scripts", root / "api", root):
                    target = base.joinpath(*parts[:size])
                    todo += [target.with_suffix(".py"), target / "__init__.py"]
        for node in ast.walk(tree):  # Scripts started by name in a subprocess.
            if isinstance(node, ast.Constant) and isinstance(node.value, str) and len(node.value) < 200:
                todo += [root / "scripts" / name for name in SCRIPT.findall(node.value)]
    return {path.relative_to(root).as_posix() for path in seen}


def relevant(changes, used):
    """``changes`` are (status, path). Anything that is not provably unrelated counts."""
    found = set()
    for status, path in changes:
        code = path.startswith(("api/", "scripts/")) and not path.startswith("api/tbt/assets/")
        if (path in ALWAYS or path in used
                or code and not path.endswith(".py")  # requirements and data read at run time
                or code and status != "M"  # an added or removed module can change an import
                or "/" not in path and not path.endswith(".md")):  # repository-wide settings
            found.add(path)
    return sorted(found)


def git(*args):
    return subprocess.run(["git", *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout


def main(base):
    if not re.fullmatch(r"[0-9a-f]{40}", base):
        raise ValueError("Expected a full commit SHA")
    if git("rev-parse", "HEAD").strip() == base:
        return []
    git("fetch", "--quiet", "--depth=1", "origin", base)
    lines = git("diff", "--name-status", "--no-renames", base, "HEAD").splitlines()
    return relevant([line.split("\t", 1) for line in lines], executed_files())


if __name__ == "__main__":
    try:
        changed = main(*sys.argv[1:])
    except (OSError, SyntaxError, TypeError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"Import code could not be compared: {type(exc).__name__}", file=sys.stderr)
        sys.exit(1)
    print("Import code changed: " + ", ".join(changed) if changed else "Import code unchanged since the dry-run",
          file=sys.stderr)
    sys.exit(bool(changed))
