# Bracket quote source time

Preserve the verified upstream update timestamp in the compact Slovak offer. Reject legacy records without that timestamp and inconsistent chronology in bracket retry, and use the upstream instant for the existing source-age gate. Do not change winner selection, provider requests, freshness policy, or previously frozen quotes.

Regression covers a stale upstream quote with a fresh local capture, a valid recent quote, and missing, future, or malformed source timestamps. Isolated exact-source replay passed; full CI and Codex review required before deployment.

Collection now records each page's actual response observation using the production UTC clock, including after the 61-second per-book gap; retained cached rows preserve their original capture. The retry fixture includes verified provider timestamps and continues testing stale/legacy fallbacks. Exact-source offline execution: the new two-page delayed response regression fails the old code and passes the candidate. Existing collector accounting, retained cache, archive failure and upstream bracket-age controls passed in the isolated source harness (5/5); full CI remains required.

**Risk:** Old cached Slovak offers without upstream timestamps will not be used by bracket retry. A fresh collector pass restores eligible rows; ordinary bounded fallback may be used when a verified quote is unavailable. Neither existing frozen quotes nor other provider request limits are changed. Per-response capture prevents false rejection of legitimate quotes updated during a scan.

**Rollback:** If a production incident requires rollback, use an owner-approved code revert of this PR, rebuild and verify the deployed revision and the next normal collector/retry receipt. Do not rewrite or delete the cache, ledger, or frozen predictions, and do not manually run the provider. A full rollback removes the source-age correction: keep bracket retry on hold if the current data cannot be trusted; resume only after the gate is restored and tested. New cache timestamp fields are backward-compatible with older readers.
