# CDB fill: manual block for missing 2020+ model statistics only

- New default-off `target_model_only` input of the manual auto lane. Run #398 (53209661246) spent its calls on 2019 rows, per the PR description.
- Scope: classified ATP, WTA and Challenger singles from 2020 that lack a serve/return, totals, first/second serve, ace or double fault value. No ITF, unclassified, doubles, older seasons, break-point-only or archive-only gaps.
- No calendar block, closeout fallback or follow-up. The run stops when the eligible queue is exhausted, even below the cap. Identity, retry, cooldown, shared budget and writer lock are unchanged.
- Evidence: backend tests passed in CI on d04af293; an independent offline check of the real queue order returned every in-scope row exactly once and none for an empty or out-of-scope queue. No provider calls.
- Known limit: main-tour rows that the tier map leaves unclassified are not asked.
- Risk: low; ordinary scheduled runs keep the default. Rollback: revert this PR.
