# C-039.C — targeted morning settlement safeguard

- Issue #2092. Reuse verified stored final matches before a targeted existing RapidAPI event detail contract, max 200 distinct stale published events; existing shared budget/odds reserve.
- Morning path replaces broad stale ACES/DF day sweep; recent enrichment retained. Additional matches are settlement-only, not canonical CDB or training inputs.
- After normal reconciliation, unresolved eligible published commitments aged at least 72 hours use canonical status void, reason void_unresolved plus explicit unresolved_reason; no manufactured winner/grade/stats. Existing KPI VOID semantics unchanged.
- Offline synthetic tests for exact scope/dedup, boundary, 200 cap, shared budget exhaustion, identity conflict, preserved settled rows, repeated void and local reuse. Initial revision CI run 47431909037: SUCCESS, 7008 passed, 3 baseline skips; all 5 new tests passed.
- No paid calls for validation, deployment, merge or data-repo writes. Rollback: revert this isolated PR. Review exact diff before release.

- C-042 review: reasons from preflight may explain pending work but can never authorize VOID. An actual failed detail or statistics lookup records evidence for the exact issued publication and market; reconciliation runs first and retains a verified result. Cap, shared budget and deferred work leave unattempted publications pending even after 72h. `attempted_events` requires a returned guarded API call; cap separately counts contacted events (including transport errors); `budget_refused` is separate. A 200-event cap allows up to 400 detail/statistics endpoint lookups before client retries; the existing shared quota remains authoritative.
- Ages 24–36h (including exactly 36h) intentionally rely on existing history/settlement and ACES/DF enrichment. C-042 passed 43 offline tests for settlement, morning publication and budget; the entry-point replay still yields a nonempty morning offer after synthetic budget refusal or endpoint failure. Prior CI 47431909037 is evidence for its historical revision only.

- C-042 hosted CI on code head `00e05338bc63499cab56d72c699b24d0673993c4`: [run 47512741996](https://github.com/BackstageTalks/tbt/actions/runs/47512741996) passed the full backend pytest step. The browser check and overall CI must be verified on the final exact revision after this documentation-only update.
