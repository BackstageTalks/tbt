# Manual request limit and API.SH K/L

Set 1–30 requests per manual run, clipped to remaining daily and rolling
allowance. One manual claim per key per day still applies. Manual K collects
ATP history and L collects WTA, reusing main/B history cursors and seen pages.
Quota, reports and archive attribution remain with the selected key.
Nightly K/L tasks remain inactive. A small limit can leave unused allowance.

52 offline tests passed. No provider dispatch. Revert this patch to restore
the previous manual form while retaining archived pages and usage.
