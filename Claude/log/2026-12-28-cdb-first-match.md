# First annual CDB partition

Coverage previously opened a missing Parquet and Matchstat players exited
before the daily build. The writer explicitly refuses empty partitions.
On January 1 only, recognize an absent current season after the verified
download. Check the receipt, both inventories and previous nonempty season.
Coverage emits WAITING_FIRST_MATCH with null coverage. The daily players
step (c + run ID) skips collection and leaves no new raw/state report.
Existing build, provider budgets, schedules and writers are unchanged.

Offline on b45ba64 with these changes, six unittest cases passed including
the two shell guards, UTC and Bratislava clock boundaries, missing committed
files, invalid evidence and returning to each reader on the next tick.
YAML and bash syntax passed. No provider, writer or production run tested.

Risk: a delayed initial write can be indistinguishable from no matches for
the first day. The summary records the wait. Missing data fails again on
January 2. Revert this PR to restore immediate reader failures.
