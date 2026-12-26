# API PRO auto-fill gap priority

Prepared on #2704. Ordinary daytime and night parents only. Keep the existing
eligibility, retry, identity, quota, writer, and calendar guards. Within ITF gap
size, prefer a known positive event/draw/day for settled matches. Do not retry
siblings of a newly confirmed empty deferred day in this run. End discovery
after five initial verified empties (at least the first priority cohort rotation
within the 20 limit). Positive, malformed, conflict or unchanged old evidence
does not qualify for the prefix stop. No extra permanent markers.

Offline paid-scope replay of the 2021 partition moved 19 same-day evidence
candidates from positions 56–82 to 1–19 among ordinary eligible rows before live
responses. 113 offline tests passed including calendar transfer, budget, child,
identity and ordering checks. No provider traffic or production changes.
Risk: isolated positive days may be discovered later. Compare verified new
fields per paid request, held siblings and prefix stops on natural runs.
Revert this commit to restore the #2704 policy.
