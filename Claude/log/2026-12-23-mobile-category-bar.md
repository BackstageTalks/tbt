# 2026-12-23: quieter category bar on phones

- **Why:** owner's request: the heading "Dnešné predikcie" is not needed above the categories (computers do not show it), the arrow box looked heavy, and the chosen category should show there are more on both sides.
- **Change, up to 900 px:** heading kept for screen readers only; the arrow is a small chevron without border or background (touch area 44 px high); a tapped category moves to the middle, in tennis and TT.
- **Unchanged:** computers, category order, locks, swipe and the thin scroll line.
- **Risk:** low, display only. **Evidence:** `tests/browser_daily_hub_visible_count_2019.py` at 320 and 390 px. Not verified on a phone.
- **Rollback:** revert the PR.
