# Hourly extras recovery

The hourly extras fallback may skip sampled tour/weeks once after at least 100 paid calls yield fewer than 0.5 new available endpoint observations per call. Remaining eligible rows retain their existing priority order. A second weak sample ends collection. Daily and run allowances, deadline, provider accounting and the single writer continue to govern every attempted call.

On 4 December, runs 47360186780 and 47371278575 stopped after 100 and 101 extras calls. Run 47374910816 subsequently found 409 markets and 411 point-by-point datasets over 1,280 calls. These observations motivate sampling a different cohort. The result of applying this change in production is unverified.

Four offline queue regression cases passed. A separate offline exercise of the actual importer extras branch raised a simulated missing-header budget exception on the first event and observed one attempt and zero rotations. The importer compiled locally. No provider traffic was generated.

One additional weak sample can spend approximately 100 attempts (plus the final event's remaining calls), within the original allowance. Cohorts excluded for one run remain eligible in later runs. Revert this PR to restore the previous first-sample stop.
