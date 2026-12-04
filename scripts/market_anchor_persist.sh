#!/usr/bin/env bash
# Persist the private market-anchor shadow report to the PRIVATE data repo and
# verify it by read-back (#2024, Codex re-review of #2040).
#
# Usage: market_anchor_persist.sh <report.json> <repo-path>
# Env:   DATA_REPO (owner/name), GH_TOKEN (used by `gh`).
#
# Every `gh` call has stdout/stderr captured and discarded: on any failure only
# a fixed message is printed, never the raw client error (which could echo
# request content or remote detail into public logs).
set -euo pipefail

fail() { echo "$1"; exit 1; }

report="${1:-}"
target="${2:-}"
[[ -n "${DATA_REPO:-}" && -n "${GH_TOKEN:-}" ]] || fail "Private destination token is not bound"
[[ -s "$report" ]] || fail "Private report missing"
[[ "$target" =~ ^research/top-value-accuracy/[0-9]{4}-[0-9]{2}-[0-9]{2}\.json$ || "$target" =~ ^research/market-anchor-shadow/[0-9]{4}-[0-9]{2}-[0-9]{2}-[A-Za-z0-9._-]{1,80}\.json$ ]] \
  || fail "Private destination path invalid"

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

state="$(gh api "repos/$DATA_REPO" --jq '[.private, .permissions.push] | map(tostring) | join(",")' 2>/dev/null)" \
  || fail "Private destination unavailable or not private"
[[ "$state" == "true,true" ]] || fail "Private destination unavailable or not private"

sha=""
if ! sha="$(gh api "repos/$DATA_REPO/contents/$target" --jq .sha 2>"$work/err")"; then
  grep -Fq 'HTTP 404' "$work/err" || fail "Private destination read failed"
  sha=""
fi

encoded="$(base64 -w0 "$report")"
args=(-f message="Market-anchor shadow aggregate (read-only, #2024)" -f content="$encoded")
[[ -z "$sha" ]] || args+=(-f sha="$sha")
gh api --method PUT "repos/$DATA_REPO/contents/$target" "${args[@]}" >/dev/null 2>&1 \
  || fail "Private write rejected"

gh api "repos/$DATA_REPO/contents/$target" --jq .content 2>/dev/null | base64 -d >"$work/readback" 2>/dev/null \
  || fail "Private read-back failed"
cmp -s "$report" "$work/readback" || fail "Private read-back mismatch"
echo "MARKET_ANCHOR_PRIVATE_PERSISTED_VERIFIED"
