# #2300 / #2343 — Preserve the serving package on rejected enrichment

Prepare the feed, comparator files, confirmed Aces O/U sidecar, bracket index
and managed media in a temporary directory. Install the validated files only
after the existing reader has accepted the enriched feed. An installation
rename error restores the prior paths. Existing source caches remain separate.

On main 7d8dfc3d the offline entry-point test accepted 48 MiB minus one byte
and 48 MiB exactly. At 48 MiB plus one byte it raised the expected error but
changed the previous package. With staging, the same fixture passes all three
cases and checks prior file digests, schema readback and five active tier views.
An injected rename failure exercises rollback. The production cap is 50,331,648
bytes. Packaging requires temporary disk space for its output. Revert the
staging change to restore previous preparation behavior.
