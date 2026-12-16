# PropLine bulk vs detail, research only

Decision and [endpoint comparison in #2385](https://github.com/BackstageTalks/tbt/issues/2385).
No production changes, workflow dispatch, CDB writes or new PropLine calls.
Keep the current fallback pending Claude's decision on a shadow comparison.

On c45ccf4c, the prediction fallback spent 243 calls for 122 matched fixtures
in run 49637249420, attaching 55 fallback winners. Run 49454354804 spent 343
calls for 171 matches and attached 62. These are individual runs.

Offline replay of 40 saved hourly v1 files from 13–15 Dec 2026 UTC, 06–20 UTC.
25 complete captures had a distinct response timestamp for each request
under the bbbf6e6b collector. 342 details across 195 event IDs, maximum delay
19.97 s. Of 4,129 detail prices, all 2,531 set outcomes and 1,598 ace/DF
milestones matched the bulk selection, bookmaker, subject, line and price.
The milestones cannot substitute for O/U markets. The 25 files did not ask
for H2H or games. Separate, asynchronous CLV samples had 137/5,262 H2H price
differences. The games snapshots were hours apart. No equivalence claim.

Run tests/test_propline_board_analysis.py with the private hourly gzip paths
as positional arguments for the 25-capture comparison. Only counts are emitted.
Python 3.12 pytest on that file, test_propline_live and test_odds_snapshot
passed 49 tests and 6 subtests. No private inputs are in the PR.

Risk is sampling bias and inferring endpoint order from timestamps. Exclude
incomplete captures. Revert this analysis PR to remove the offline test and
note. No operational rollback is necessary.


Review #2409 · Rebased on 594139874. Recheck offline coverage against the current base. No live research or provider dispatch. CI pending on this revision. Risk: integration regressions. Rollback: restore ddb77963cfad253a86007f99d35c82711969737f after checking branch head.
