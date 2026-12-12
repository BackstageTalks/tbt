# Private calibrated VALUE arm

Only the private shadow archive gets a Platt copy of each live VALUE row.
Immutable nested betting evidence remains original. Filter replay uses positive_ev.
No public selection/model change or provider calls. No activation requested.

Frozen source ledger 868622776. Train on 1,516 resolved match predictions by
2026-09-12 Bratislava, logit input, sklearn LogisticRegression C=1.
Holdout 2026-09-13 to 2026-12-11. Same matches and original published prices.

| Metric | Before | Private Platt |
|---|---:|---:|
| All match log loss | 0.571728 | 0.572483 |
| All match Brier | 0.194974 | 0.195274 |
| TOP hit rate | 191/344 | 191/344 |
| VALUE ROI | -2.09% | -2.09% |
| VALUE published | 124 | 124 |
| Tips/day mean | 55.11 | 55.11 |
| Days with tips | 88/90 | 88/90 |

Research only. Aggregate calibration worsens slightly. ROI and daily floors fail.
Check live issued identities and closing coverage before any comparison.
74 offline checks passed. Revert to stop the additional private arm.
