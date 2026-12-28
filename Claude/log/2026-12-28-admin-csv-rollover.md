# Admin CSV readiness and year boundary

The split admin lacked aceWithoutMarketOdds. A priced publication failed in the generated
module on b45ba64 with ReferenceError. Pass the original helper and a live archive status,
distinguish loading from unavailable and empty data, and retry one transient gateway failure
in the export tab. Keep the existing authorization and complete-ledger requirements.
Pass page outage flags to the client to prevent downloads after mid-read degradation.
Name CSV files by Bratislava calendar date. No history cut at New Year.

Offline checks passed for the generated module, both exports with Dec/Jan rows, partial
and failed reads, recovery and local midnight. The Chromium fixture exercises 121 result
rows and 244 published rows. Before HTML is the output of the original partial renderer
on b45ba64. CI captures the old and ready panels at 390 and 1280 px on synthetic data.

An unavailable archive still blocks export. One extra read may occur on a gateway error.
Revert this PR to restore the previous interface. No migration or provider calls.
