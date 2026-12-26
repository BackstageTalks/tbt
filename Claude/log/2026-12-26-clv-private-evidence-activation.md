# Enable prospective private CLV evidence on the existing production clocks

Resolve each existing repository variable exactly once before its consumer:
unset/empty or lowercase `true` enables capture only in BackstageTalks/tbt on
main; lowercase `false` is the kill switch, and every other nonempty value
fails closed. Use the same resolved actual-start flag for the authenticated
worker header, archive-step condition, and archive script environment. The
issued-identity capture remains inside the existing morning prepared-publication
readback gate, including the existing stale-deploy guard.

No new provider requests, public artifacts, prediction/model/KPI/odds changes,
CDB writes, or scheduler/cadence changes. Existing private-only writer, immutable
create-only evidence, verification/readback, failure handling and protected
response cleanup remain unchanged. No historical CLV result is implied:
measurement still requires independent paired receipts, exact identity and
valid closing quotes.

Test evidence: 109 focused policy/consumer contract cases passed in a local
read-only harness executing the exact candidate workflow shell (mocked
publication command). The expanded HTTP private-log/cleanup regression,
including degraded responses and simulated archive failure, runs in CI.
Independent review and green CI are required before merge. Rollback: set
both repository variables explicitly to `false` or revert this revision.

Follow-up: exact provider response observation replaces scan-start time for
explicit actual-start receipts. Cache timestamps are retained and evidence is
replayed chronologically. Completed scan timestamp bounds the retained receipts;
a regressing UTC clock defers new receipts and marks the history incomplete.
The ordinary scheduling/settlement clocks remain unchanged. Four exact scan
regressions failed the baseline and passed the candidate locally (real receipt
validator, mocked provider): kickoff during scan, independent response times,
cached impossible clock still quarantined, and UTC regression. No new calls.

Second review: the native daily calendar aggregates multiple category responses.
Capture exact HTTP receipt time per status-category call using the existing
with_receipt path (no new requests), preserve cached times, and align a
private sidecar to individual event rows. Missing, stale, or contradictory
category chronology fails closed instead of substituting batch completion.
The regression marker invalidates incomplete history even if a terminal
conflicting response settles the event. Both new review regressions fail the
previous candidate and pass this fix; all six scan regressions pass locally
with the real category aggregation and receipt validator, synthetic provider.
