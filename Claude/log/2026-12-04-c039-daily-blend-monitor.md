# C-039.D — Daily shadow blend monitor

- Issue #2093, base 145cb9574aab6200916475b49b3c9688f8c7c60f. Preserve #2077 fixed config and earliest-publication admission; add optional settlement cutoff for daily 30-day paired Brier and logloss.
- Bootstrap 2,000 replicates, seed 2077, canonical match clusters, paired percentile CI for blend minus market. Output aggregates only, with explicit insufficient sample/empty outcomes and timing basis. Runs after morning pipeline; no paid API or serving/selection/model/KPI changes.
- Tests: deterministic synthetic paired loss/CI, exact settlement boundary including old issue, dedup/invalid market/future outcome, manifest mismatch, aggregate-only output.
- Local checkout unavailable (DNS); full pytest and exact-head change-note checker/CI pending; no run claimed yet. C-038.2 draft #2096 not in main at base; optional integration coordinated there.
- Rollback: revert PR; no production data change.

- Shared action audit updated identically to #2096: explicit implementation/step-ID audit of each additional pinned upload action, original 18 checks unchanged. Initial C-038.2 CI found the count mismatch, fixed here independently to preserve mergeability in either order. Scorecard optional hook is in #2096. New exact-head CI pending.
