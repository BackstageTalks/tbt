# Two manual SportsAPI Pro tests, both off by default

- **Change:** two manual workflows read a few fixed 2026 dates from the free plan of SportsAPI Pro (table tennis, handball, tennis) and print counts only: at most 9 and 12 data requests, plus one status request each. Requested by the owner on 30 December 2026.
- **Unchanged:** web, API, models, picks, results, databases and every scheduled job. Nothing runs without its variable and a typed confirmation.
- **Test evidence:** 23 offline tests with invented data; no request was sent.
- **Risk:** low. The merge deploys the unchanged site once. The first answer may also count the status request, later ones must count exactly one.
- **Rollback:** revert the PR or remove the two variables.
