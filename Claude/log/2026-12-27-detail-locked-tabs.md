# Match detail: name and level of a locked tab are apart

- Findings: N3, P2-06 and the tab part of P3-03 of the re-audit #2722.
- Change: styles only. A locked tab shows its name and, on the next line, the needed level as a small label (before: "Model víťazaGOLD"). Even gaps between the tabs. The lock itself is unchanged.
- Tests: `tests/browser_match_detail_locked_tabs.py`: six languages at 360×640 and Slovak at 390, 768, 1280 and 1440 px, four levels; a tap shows the lock and never the content.
- Not included: missing German, Polish and Hungarian names of these tabs.
- Risk: low. Rollback: revert this commit.
