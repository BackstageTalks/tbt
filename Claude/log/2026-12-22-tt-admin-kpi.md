# 2026-12-22: Admin group for table tennis and TT KPI cards

**Change:** Admin has a group Stolný tenis with two sections. TT karty holds names, switches and level access. TT KPI sets the four cards above the TT offer like Dashboard · KPI does for tennis: metric (today's picks, hit rate, average odds, ROI, yield), period (3 to 365 days, all, or automatic: the highest value), caption, fourth card on or off, with a live preview.
**Config:** `dashboard.tt_hub.kpi_cards`, `kpi_captions`, `fourth_card`, validated on publish. An earlier `kpi_days` stays the default period, so nothing changes until a new choice is published.
**Tests:** `tests/browser_tt_page.py`, `tests/browser_admin_split.py`, `tests/browser_admin_ux_audit_navigation.py`, `tests/test_tt_cards.py`. **Rollback:** revert.
