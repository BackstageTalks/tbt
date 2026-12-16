# TennisRaptor ACE / double-fault read-only pilot

- Isolated one-shot branch, no production deployment or CDB/model changes. Existing RAPIDAPI_KEY, owner's confirmed FREE BASIC subscription. At most 30 requests; existing shared budget/reserve and host-specific rate limit; no retries; fail closed on budget/auth errors. Scope: documented paginated /matches (100/page), one exploratory include=stats attempt, then per-match /stats where has_stats=true; measure ACE/DF separately, distinguish 0 from null. Use scoped read-only hash-verified CDB where available; strict exact date/full names/winner/game totals, NULL-only estimates, conflicting or ambiguous rows rejected. No raw payloads, private CDB data or secrets in public logs/artifacts.
- BEFORE: no authenticated requests or CDB deltas verified. AFTER target: aggregated observed request/response counts and candidate NULL fills per request, not production writes. Exact date rule may undercount historical Sackmann records dated to tournament start.
- Offline self-test passed locally (zero vs null, invalid counts, identity orientation, duplicates and conflicts, mocked bounded probe). GitHub pytest: 1 passed. Live run completed and independently read back: run 49727180208, job 153184394025, tested commit 9159a46f21aa265adef1ee40946ff2c5779e51e1.
- Rollback: do not merge. No scheduled job, write, model or frontend change.

## Verified pilot result (2026-12-16)

- Source snapshot manifest SHA-256: 0a6ea13958237ee55780c80601545388e7e930d22852a547f9e15e53c5bec517 (verified, no provider calls during snapshot download).
- 30 provider requests, 969 remaining reported. 800 listed matches on 8 pages; 577 flagged has_stats. Extra include=stats call returned 100 rows, zero embedded target stats. All 21 selected detail requests returned all four ACE/DF values (84 values; 16 valid zeroes, no empty response).
- 12 strictly paired CDB matches (48 values), 9 unpaired; 30 duplicate values, 10 new ACE and 8 new DF NULL-fill candidates across 5 matches; 0.6 candidate values/request overall. 0 CDB writes.
- Challenger 2026: 36 strictly paired gap candidates on 100-row page, 4 detail matches yielded 16 new values (8 ACE, 8 DF). WTA main 2026: 2 new ACE values. ITF-M 2025: 16 duplicate values, no gain on the sampled matches. ITF-W 2025 and WTA125 2026 had unpaired samples and real gain is unknown; recent ITF 2026 pages lacked has_stats flags. Exact-day and name pairing are conservative, not proof of no other coverage. No conflict/ambiguous row admitted.
- Recommendation: targeted Challenger gap harvesting first, no blanket ITF spending. Test date/tournament/native identity alignment for unpaired rows offline before another live run; stay within free plan and shared budget. Pilot only, no merge/deploy. No additional provider requests authorized by this log-only update.

## Focused follow-up (offline fixture only)
- Optional `--focused {Challenger-2026,ITF-M-2026,ITF-W-2026}` requires `--history` and `--snapshot-report`. Verify stable-download receipt, bundle SHA-256, canonical history inventory and all read partition digests before client creation. No calls if no cohort gaps; one capped 30-row discovery page, at most six matched-gap details, no retry. Ignore explicitly unavailable stats, deduplicate/quarantine source and canonical identity collisions, require correct response ID and four bilateral ACE/DF values.
- Offline fixtures: verified vs missing/tampered/extra partitions, zero calls on empty cohort, one bounded page and exact missing pairs, series targeting unknown availability, duplicate ambiguity, wrong response identity, original self-test and CLI gate. No workflow trigger change; no live calls, deployment, or CDB write.

The focused mode additionally refuses provider calls when the shared RapidAPI reservation is not available.
