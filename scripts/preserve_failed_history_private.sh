#!/usr/bin/env bash
# A runner-local rescue bundle. No canonical update or public fallback.
set -Eeuo pipefail
umask 077
trap 'printf "::error::Private history preservation failed. No public fallback was used.\n" >&2' ERR

[[ "${GITHUB_REPOSITORY:-}" == BackstageTalks/tbt ]]
[[ "${GITHUB_REF:-}" == refs/heads/main ]]
[[ "${GITHUB_RUN_ID:-}" =~ ^[0-9]+$ && "${GITHUB_RUN_ATTEMPT:-}" =~ ^[0-9]+$ ]]
[[ -n "${TBT_DATA_GH_TOKEN:-}" ]]
export GH_HOST=github.com GH_TOKEN="$TBT_DATA_GH_TOKEN"
repo=BackstageTalks/tbt-data
[[ "${TBT_DATA_REPOSITORY:-$repo}" == "$repo" ]]

root=.cache/tbt/history
shopt -s nullglob
parts=("$root"/history-*.parquet)
if (( ${#parts[@]} == 0 )); then
  printf 'Private history rescue: no local partitions; nothing published.\n'
  exit 0
fi
# Never send to a repository whose privacy could not be verified.
visibility="$(gh repo view "$repo" --json nameWithOwner,visibility --jq \
  '[.nameWithOwner, .visibility] | @tsv' 2>/dev/null)"
[[ "$visibility" == $'BackstageTalks/tbt-data\tPRIVATE' ]]

tmp="$(mktemp -d)"
trap 'rm -rf -- "$tmp"' EXIT
mkdir "$tmp/store" "$tmp/readback"
optional=(history_manifest.json download_progress.json download_report.json
          history_provider_quarantine.json statistics_expected.json)
files=("${parts[@]}")
for n in "${optional[@]}"; do
  if [[ -e "$root/$n" || -L "$root/$n" ]]; then files+=("$root/$n"); fi
done
for file in "${files[@]}"; do
  [[ -f "$file" && ! -L "$file" ]]
  [[ "${file##*/}" =~ ^[A-Za-z0-9_.-]+$ ]]
  cp -- "$file" "$tmp/store/"
done
(
  cd "$tmp/store"
  sha256sum -- * > SHA256SUMS
  sha256sum --strict -c SHA256SUMS >/dev/null 2>&1
)
tag="blinq-history-recovery-${GITHUB_RUN_ID}-${GITHUB_RUN_ATTEMPT}"
# New non-canonical tag, never overwrite. Leave failed readback evidence private.
gh release create "$tag" "$tmp/store/"* -R "$repo" --target main \
  --prerelease --latest=false --title 'Private failed-history recovery' \
  --notes 'Recovery only. Not a canonical CDB release.' >/dev/null 2>&1
gh release download "$tag" -R "$repo" -D "$tmp/readback" >/dev/null 2>&1
cmp -s "$tmp/store/SHA256SUMS" "$tmp/readback/SHA256SUMS"
(
  cd "$tmp/readback"
  sha256sum --strict -c SHA256SUMS >/dev/null 2>&1
)
printf 'Private history rescue: verified readback of %s files.\n' "${#files[@]}"
