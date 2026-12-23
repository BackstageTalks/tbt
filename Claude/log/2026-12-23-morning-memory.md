# Morning run: less memory for the match history (#2224)

- **Why:** the 23 December morning run peaked at 14.7 GB of 16 and skipped `offer_shadow` and `propline_capture` for lack of memory.
- **Change:** the morning run shares repeated strings while loading the history, and drops the champion replay context after its last use (the comparator). Other runs load as before.
- **Evidence:** history 2025 and 2026 (197,905 matches): 4,368 to 3,415 MiB (-22 %), all records identical by SHA-256. The published offer is byte-identical in `tests/test_history_offer_equivalence.py`.
- **Open:** the saving in a real morning run is not measured yet; compare the `memory_checkpoint` lines.
- **Rollback:** revert the PR.
