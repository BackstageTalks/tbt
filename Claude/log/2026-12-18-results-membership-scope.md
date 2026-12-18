# Results membership scope and offer labels

- Results offer filter names now match the daily offer. “All categories” is distinct from the membership scope. Use a single native selector on desktop and narrow layouts, including when mobile filters are collapsed.
- Admin: All and Bronze–Diamond. Members: All authorized results or their own tier, using server-authorized rows and own entitlement sections without reselecting issued account allocations. Changing the scope refreshes the table and KPIs. Missing entitlement rules do not turn into a verified 0–0.
- Evidence: local Chromium fixtures on base `8384373b`. `browser_member_results.py` passed five account levels at 1440, 831 and 390 CSS px, across scope changes, KPI updates, stale scope and denied category. `browser_results_multiselect.py`, `browser_results_betting_day.py`, and `browser_elite_results_admin_rules.py` also passed. No live accounts, production data or paid provider calls used.
- Risk: broader frontend CSS cascade and stale feed metadata. Account access continues to be enforced by the unchanged server. Rollback: revert this PR, including the two cache-bust parameters in `web/index.html`.
