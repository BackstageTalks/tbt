# Admin → Horný panel regulates every header icon

- Change: each level lists all ten header icons instead of five. Admin sets their order, shows or hides them and locks them. A locked icon cannot be changed by the member, an unlocked one can.
- Owner's rule: access comes first. Without access in Zobrazenie (INFO & LIVE for Live radar) the header shows no such icon, on phones and desktop. Before, it showed a padlock. The logo menu still lists the item with its padlock.
- The level's rule now applies on desktop too. A level Admin has not arranged keeps today's desktop order.
- The member's own choice is never erased: when access returns, the icon follows it again.
- Layout: one compact row per icon with ↑ ↓ and its access state. The preview scrolls like the real strip.
- Saved rules with the five quick icons stay valid: Tennis goes first and the missing icons last.
- Checks: exact validator (five quick icons or all ten); browser checks at 320, 390 and 1440 px, now also in CI; separate Admin module; storage and sync contracts.
- Rollback: revert this commit. An older Admin cannot publish a ten-icon rule, so that level must be saved again there.
