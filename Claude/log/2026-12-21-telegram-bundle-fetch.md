# Reduce repeated GitHub release lookups

Related to #2300. During the long queue wait, retrieve the two mandatory assets with a single release lookup per snapshot. Keep each attempt isolated to prevent reuse of missing files. Keep SHA, length, confirmation and finality checks. No change to schedules, paid providers or delivery rules.

83 offline Telegram tests passed on e5d52efa plus this change. A private read-only snapshot fetch passed checksum and confirmation. No send. This halves CLI invocations for that pair, not total HTTP requests. It does not prove which client exhausted the shared GitHub quota.

Risk: downloaded files no longer remain in the temporary attempt directory. All consumers use the returned snapshot. Revert this commit to restore separate downloads.
