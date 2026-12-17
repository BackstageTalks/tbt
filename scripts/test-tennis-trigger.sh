#!/bin/bash
set -euo pipefail
export GITHUB_REPOSITORY=fixture GITHUB_RUN_ID=123
gate=$(sed -n '/^          set -eo pipefail$/,/^          PY$/p' .github/workflows/tennis-nightly.yml | sed 's/^          //;s/datetime.now(zone).date()/tick.date()/')
grep -q 'Outside local trigger time' <<< "$gate"
gh() { echo "$instant"; }
export -f gh
for instant in 2026-03-29T01:00:00Z 2026-10-25T00:30:00Z 2026-10-25T01:30:00Z 2026-12-17T01:30:00Z; do
  export instant
  echo "Expect pass $instant"
  bash -c "$gate"
done
for instant in 2026-03-29T00:59:00Z 2026-07-17T01:30:00Z 2026-12-17T00:30:00Z; do
  export instant
  echo "Expect rejection $instant"
  if bash -c "$gate"; then exit 1; fi
done
