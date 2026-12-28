# TT: a notice also when a price is added

Owner request: a pick without a Slovak price is unusable, so its first price must notify like a new pick. No separate switch.

- LOCKS that were offered without a price send one notice when the first price comes ("TT · doplnený kurz"). LOCKS added during the day with a price send one too. TOP picks always have a price, their notice is unchanged.
- One notice per match and device. A second bookmaker or a changed price sends nothing. A Czech price does not count and does not use up the notice. A match in both TOP and LOCKS is one notice.
- The notice respects the member's access to LOCKS and names the match and its start, never the pick or the price.
- A small marker in the notice table remembers the matches that wait for a price. The first run of a day, also after the deployment, stores its time and sends nothing for prices already shown.

No change to issued picks, the board, results or requests. Rollback: revert.
