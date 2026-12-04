# C-039.D — Daily shadow blend monitor

- Issue #2093, base 145cb9574aab6200916475b49b3c9688f8c7c60f. Preserve #2077 fixed config and earliest-publication admission; add optional settlement cutoff for daily 30-day paired Brier and logloss.
- Bootstrap 2,000 replicates, seed 2077, canonical match clusters, paired percentile CI for blend minus market. Output aggregates only, with explicit insufficient sample/empty outcomes and timing basis. Runs after morning pipeline; no paid API or serving/selection/model/KPI changes.
- Tests: deterministic synthetic paired loss/CI, exact settlement boundary including old issue, dedup/invalid market/future outcome, manifest mismatch, aggregate-only output.
- Local checkout unavailable (DNS); full pytest and exact-head change-note checker/Pre-review exact-head CI run 47430887258: SUCCESS, 7006 passed, 3 baseline skips; all 3 new tests passed; no run claimed yet. C-038.2 draft #2096 not in main at base; optional integration coordinated there.
- Rollback: revert PR; no production data change.

- Shared action audit updated identically to #2096: explicit implementation/step-ID audit of each additional pinned upload action, original 18 checks unchanged. Initial C-038.2 CI found the count mismatch, fixed here independently to preserve mergeability in either order. Scorecard optional hook is in #2096. New Pre-review exact-head CI run 47430887258: SUCCESS, 7006 passed, 3 baseline skips; all 3 new tests passed.

- Verified pre-review head: CI run 47430887258 SUCCESS (7006 passed, 3 baseline skips; all 3 daily blend tests passed). Review: reject and count missing match_id/event_id before daily dedup/admission; cluster only by real match_id; defensively exclude and count missing cluster keys in aggregate. The existing private retrospective admission remains unchanged. Added missing-identity regression tests. Revised head requires fresh CI before ready.
