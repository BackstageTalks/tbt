# Point-by-point of Challenger and ITF matches

- **Why:** break point totals are missing for most ITF matches and part of the Challenger ones, and API PRO leaves requests unused in the evening. The older `extras` mode stores only counts of the points, so the points themselves were lost.
- **Change:** `scripts/pbp_archive.py` and the workflow `pbp-archive.yml` store the points privately in tbt-data (`research/tennis-jobs/pbp/`). Challenger first, then ITF, newest first, 2026 and 2025.
- **Left out:** matches without serve statistics. Of 5,598 asked earlier none had points; about 15,000 requests are saved in 2026.
- **Requests:** one per match, reserved in the shared budget. After 22:00 Bratislava it may use what is left of the 14,500, at most 3,000 a run.
- **Unchanged:** CDB, model, picks, web. Whether break points from the points help the model must be measured first.
- **Evidence:** unit tests; one real ITF match replayed offline gave exactly the serve points already in the CDB (51 and 37).
- **Rollback:** revert the PR. The private files can stay.
