# Pulse SK CLV offline proof (#2352)

Prepared on main, diagnostic-only. closing_receipts recognizes explicitly proven Pulse contracts;
the new offline aggregate entry point reads local verified ledger and research gzip files.
Legacy schema-1 archive timestamps are collection start, not actual page receipt. The caller
must independently verify the archive completion bound, and supply its SHA256.
Without that evidence or actual-start evidence, the publication cannot enter CLV.
Archive market IDs are absent: only an unambiguous canonical full-time two-way contract
with identical provider event, bookmaker, players, market, side and line can be used.
No provider calls, no workflow changes, no model/CDB writes.
Run: python scripts/pulse_sk_clv.py --ledger ledger.json --archives archives.json
Archive manifest is a list of {path, sha256, completed_at}.
Use verified private release ledger only; no raw data in output or repo.
Six offline unit tests and empty-input CLI smoke passed. Real ledger unavailable here;
Claude must verify the private actual schema, provenance, coverage and publication category
mapping, before any merge. No real CLV or ROI claim. Rollback: discard this draft.
