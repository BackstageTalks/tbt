# Manual request presets and API.SH K/L

Choose 50 (default), 250, 500 or 1000 requests. Manual runs can use the
remaining 1000 per account over 31 days including nightly spend, so a large
run can pause subsequent collection. Nightly retains its 30/960 pacing.
One manual claim per key per day still applies. Manual K collects ATP history
and L collects WTA, reusing main/B history cursors and seen pages.
Quota, reports and archive attribution remain with the selected key.
Nightly K/L tasks remain inactive.

Offline CLI tests cover all four presets and remaining quota. No live dispatch.
Revert this PR to restore the previous manual form and retain usage history.
