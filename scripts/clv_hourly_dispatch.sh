# Sourced by the serialized, externally-clocked Match Status CLV job.
# The opening 20 minutes cover slightly delayed :00/:10/:15 ticks, while
# keeping the same one-opportunity-per-UTC-hour capture cadence.
clv_read_hourly_clock() {
  local now
  now="$(date -u '+%Y-%m-%dT%H %M')" || return 1
  [[ "$now" =~ ^([0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2})\ ([0-5][0-9])$ ]] || return 1
  if (( 10#${BASH_REMATCH[2]} < 20 )); then
    printf '%s\n' "${BASH_REMATCH[1]}"
  fi
}

clv_count_slot_runs() {
  local workflow="$1" slot="$2" payload total
  payload="$(gh api -X GET "repos/$GITHUB_REPOSITORY/actions/workflows/$workflow/runs" \
    -f event=workflow_dispatch -f branch=main -f per_page=1 -f created="${slot}:00:00Z..${slot}:59:59Z")" || return 1
  total="$(jq -er '
    if (.workflow_runs | type) == "array" and (.total_count | type) == "number"
       and .total_count >= 0 and (.total_count == (.total_count | floor))
       and (.workflow_runs | length) == ([1,.total_count] | min)
    then .total_count else error("Invalid CLV workflow history") end
  ' <<<"$payload")" || return 1
  printf '%s\n' "$total"
}

clv_unused_hourly_slot() {
  local workflow="$1" slot count checked
  slot="$(clv_read_hourly_clock)" || return 1
  if [[ -z "$slot" ]]; then
    echo "$workflow: outside the CLV hourly window." >&2
    return 0
  fi
  count="$(clv_count_slot_runs "$workflow" "$slot")" || return 1
  # Treat every visible dispatch as occupying the slot, including failed,
  # skipped, manual and publication runs. Failure may follow provider spend,
  # so this hourly path never auto-retries a visible failed dispatch.
  if [[ "$count" != 0 ]]; then
    echo "$workflow: another dispatch already occupies $slot UTC." >&2
    return 0
  fi
  checked="$(clv_read_hourly_clock)" || return 1
  if [[ "$checked" != "$slot" ]]; then
    echo "$workflow: the UTC slot changed during preflight." >&2
    return 0
  fi
  printf '%s\n' "$slot"
}

clv_check_slot_submission() {
  local workflow="$1" slot="$2" count attempt
  # Keep the serialized dispatcher until the dispatch appears in GitHub's
  # index. Never retry the submission: a timeout is not proof of no dispatch.
  for attempt in 1 2 3 4 5 6 7 8; do
    count="$(clv_count_slot_runs "$workflow" "$slot")" || return 1
    if [[ "$count" != 0 ]]; then
      echo "$workflow: dispatch visible in $slot UTC; capture not yet verified."
      return 0
    fi
    sleep 2
  done
  echo "::warning::$workflow dispatch submitted but not yet independently visible." >&2
  return 1
}
