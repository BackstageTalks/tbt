# 2026-12-19: TennisAPI fill stops re-asking for ITF matches without statistics

**Observed (14-19 December, 33,275 ITF statistics calls):** 8,777 came back empty, 8,549 of them for qualifying rounds; main-draw calls returned data in about 99% of cases. Empty matches were asked again every 30 days, and about a third of the successful rows gained only archive detail that no model reads.
**Change:** an empty answer received at least 7 days after the match is retried after 180 days instead of 30. An earlier empty answer still gets its retry after 30 days. Rows missing a value used by a model come before rows missing archive detail only. Quotas, limits, keys, NULL-only import and the model are unchanged.
**Limit:** qualifying matches that the provider never covers stay without statistics. **Rollback:** revert PR.
