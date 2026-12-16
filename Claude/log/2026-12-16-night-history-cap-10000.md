# Night history cap 10 000

- Change: shared night history cap 5 000 -> 10 000, and night history must leave 4 500 shared requests for morning/daytime. Owner request.
- Unchanged: daily ceiling 14 500, provider reserve 500, ITF 1 000/day, night window, 6 req/s, per-run caps, writer lock.
- Evidence: `tests/test_shared_api_budget.py` and `tests/test_api_closeout_workflow.py` cover the cap, the daytime floor and unaffected refresh calls.
- Risk: on 2026-12-15 about 6 500 requests were used between 03:05 and 22:05 Bratislava, so a fully used night can exhaust the day before the evening. Little effect while only ITF (1 000/day) remains in the cdb-fill queue.
- Rollback: revert this commit and redeploy the budget API.
