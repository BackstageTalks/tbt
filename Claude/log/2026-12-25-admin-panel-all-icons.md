# Admin → Horný panel lists every icon

- Change: each level now lists all ten header icons instead of five. Admin sets their order, hides them or locks them.
- Access stays where it was: Zobrazenie decides, and INFO & LIVE for Live radar. The editor grants nothing; each row says whether the level has access and where to turn it on.
- Layout: one compact row per icon with ↑ ↓, so ten icons fit a phone. The preview scrolls like the real strip.
- Saved rules with the five quick icons stay valid: Tennis goes first and the missing icons last, exactly as members see it today.
- Checks: validator accepts either the quick icons or all ten, nothing else; browser checks of the editor at 390 and 1440 px and of the separate Admin module.
- Rollback: revert this commit. If a ten-icon order was already published, the older web ignores the extra icons, but publishing from the older Admin needs that rule saved again.
