## Matchstat private raw pool

The 22 Dec build (51010463675) listed 1,919 downloaded JSON files shortly before shared GitHub quota failure. Both players and build fetched the same historical pool. Exact attribution across concurrent jobs is unavailable.

Reuse a private ZIP alongside the original assets. Match every member to the current release inventory by name, size and digest. Only missing or changed files require separate downloads. Stop on incomplete verification. A first cold fetch still requires individual requests and now checks GitHub core balance with a provisional 500-request margin plus metadata. The margin is not a reservation. No provider policy or CDB writer changes.

32 targeted tests passed including 2,004 synthetic files restored with one archive asset request. Production savings need natural readback. Risks include storage growth and an unavailable archive blocking this optional job. Revert this PR to restore the previous workflow. Original raw files remain in place.

Review follow-up. Discard a broken cache and recover from the original assets only under the full headroom check. Recheck concurrent consumption every 100 files. 33 targeted tests passed. The existing latest-100-release lookup scope is unchanged.
