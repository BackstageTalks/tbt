# Empty-event cohort diagnostics (#2440)

The existing prior-empty scheduler reports totals but cannot separate the deferred/cooled/probe-eligible candidates by UTC year, tour and regular vs ITF-like lane. This change adds aggregate-only counters at existing iterator branches and an independent denominator/scan completeness marker. No change to ordering, eligibility, caps, quota, writer, API requests, model or production settings. Candidate counts are not paid calls or persisted gains; partial scans are explicitly marked incomplete.

Offline verification: 13 existing direct iterator tests passed against both exact base and candidate; two new targeted regressions passed on the candidate. Sixteen paired order and paid-probe-counter traces were identical. Actual downloader report assignment exercised in isolation and Python source parsed; full downloader-dependent suite and hosted CI not run locally. No live run or provider contact. Review full CI and the next natural report before declaring runtime verified.

Risk: an extra aggregate classification pass over an already materialized list and aggregate diagnostic payload; no eager consumption of lazy iterables. Revert the PR to remove the reporting-only counters and tests.
