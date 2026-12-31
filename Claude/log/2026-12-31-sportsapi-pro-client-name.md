# SportsAPI Pro tests name the application

- **Change:** the two manual SportsAPI Pro tests send the truthful name `BlinQ-Research-Pilot/1.0`, as the provider documents for Python clients. The first run was refused with 403 before any data request. Approved by the owner on 31 December 2026.
- **Unchanged:** routes, caps, confirmations and both variables (off). Web, models and databases are not touched.
- **Test evidence:** 25 offline tests; no request was sent.
- **Risk:** low. The cause of the 403 is proved only by the next run.
- **Rollback:** revert.
