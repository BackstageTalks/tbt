# CDB statistics eligibility audit

Scheduled run 51052910146 grouped 248043 rejects under one ID bucket.
Read-only replay of digest-checked history partitions using completed rows
and cdb_fill.family found the same total. All had hist-js match and provider
keys. Historical source labels were qual_chall 162323, main 82612 and
qualifying 3108. No exact native event counterpart in the same tour on the
same date with both player IDs and winner matched. Historical IDs may use
different player namespaces or tournament-week dates. No guessed crosswalk,
CDB writes or external tennis requests.

Expose aggregate subreasons on the existing plan while retaining the original
bucket and eligibility. Numeric conflicts count distinct positive ID strings,
as in event_id. No raw claims are logged. 49 local tests passed across
test_recover_native_event_id and test_targeted_statistics_gapfill.
Check the new sum against the original bucket on the next natural run after
deployment. Revert the commit to remove the diagnostic.
