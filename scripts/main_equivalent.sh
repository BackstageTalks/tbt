#!/usr/bin/env bash
# Exit 0 if origin/main equals SHA, or is ahead of SHA only by commits that
# touch Claude/handoff/ (Claude <-> Codex notes, never runtime code).
set -euo pipefail
sha="$1"
git fetch -q origin main --depth=50
main="$(git rev-parse origin/main)"
[[ "$main" == "$sha" ]] && exit 0
git merge-base --is-ancestor "$sha" "$main" 2>/dev/null || exit 1
changed="$(git diff --name-only "$sha" "$main")"
[[ -n "$changed" ]] || exit 1
if grep -qv '^Claude/handoff/' <<<"$changed"; then exit 1; fi
echo "main $main is ahead of $sha only by Claude/handoff/ notes"
