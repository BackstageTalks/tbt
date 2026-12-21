## #2440 CDB opening budget
Report the opening daytime headroom after the existing prediction reserve, independently of total shared balance. Night reporting stays separate. This snapshot cannot authorize calls. Other limits and concurrent reservations can reduce actual availability.
Offline checks passed (136 tests across shared budget, opening balance, quota skip, CDB fill and hourly evening). No paid requests or production writes during tests. Revert this commit to remove the extra reporting.
