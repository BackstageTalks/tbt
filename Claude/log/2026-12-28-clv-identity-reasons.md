# Prospective CLV evidence

The confirmation command already logs the archive summary. Count incomplete
records by fixed reason only. Never log exception text or record values.
Require the frozen player order for Pulse closing quotes. No backfill.

Offline regression on base 7097a16: reversed players were accepted and
six missing-field cases had no reason. With this patch 18 unittest cases
and four native publication tests pass. The synthetic id-only app fixture
(no match_id) joins a pinned identity, explicit start archive and last
eligible quote. It does not establish a real production pair.

Risk: fewer comparable quotes if a provider reverses players. Revert this
PR to restore prior matching and reporting. Production remains NOT_MEASURED.

Rechecked against main 0edccc46 with the PR files overlaid. All 18 archive
and Pulse unittest cases and four native publication functions passed offline.
