# Private daily scorecard (C-032 / #2065)

- Read-only local artifact evaluation for the 14 agreed C-031 criteria. Inputs are existing ledger/manifest, ITF gate status, shared budget summary, optional source-yield audit, serving readback, match-status snapshot, Telegram parity and CDB stable-download report. No network or provider calls, workflow, model, KPI, release or configuration changes.
- Wilson 95% lower bound >= 0.75 only after >=100 decided observations and >=30 distinct betting days per category, rolling 90 days. No rounding at decision boundary; no decision without verified ledger. Duplicate conflicts fail closed.
- Explicit NOT_MEASURED for missing complete approved filter replay, independent CDB continuity, same-window validated daily data gain, full member render, visual evidence, recovery and operational inventories. Reservations are not billed calls. Scheduled time is not actual start. ITF quarantine is reported separately, gate status scope is ITF only.
- Private exclusive local JSON and short aggregate text output (0600 on POSIX); no individual records or public metrics log.
- Synthetic offline tests added, including exact Wilson transition 83/100 FAIL vs 84/100 PASS, malformed ace evidence and empty-day coverage. Exact CI and native change-note checker still require verification; no production result claimed.
- Risk: incomplete or stale local inputs deliberately produce NOT_MEASURED. This is a measurement script only, not a publication gate. Rollback: discard draft or revert reviewed code commit; no persisted data affected.
