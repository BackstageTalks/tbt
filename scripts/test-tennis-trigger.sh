#!/bin/bash
# Execute the actual workflow gate, with runner time and gh replaced locally.
set -euo pipefail
export GITHUB_REPOSITORY=fixture GITHUB_RUN_ID=123
gate=$(sed -n '/^          set -eo pipefail$/,/^          test "/p' .github/workflows/tennis-nightly.yml)
[[ "$gate" == *'=$('* && "$gate" == *'test "'* ]]
gh() { echo "$instant"; }
date() {
  if [[ "$1" == +%F ]]; then echo "${instant:0:10}"; else command date "$@"; fi
}
export -f gh date
for instant in 2026-03-29T01:00Z 2026-10-25T00:30Z 2026-10-25T01:30Z 2026-12-17T01:30Z; do
  export instant
  bash -c "$gate"
done
for instant in 2026-03-29T00:59Z 2026-07-17T01:30Z 2026-12-17T00:30Z; do
  export instant
  if bash -c "$gate"; then exit 1; fi
done
