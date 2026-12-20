# 2026-12-20: archived API.SH histories reach the CDB

**Why:** the nightly job only archived API.SH. Its serve-point counts were never used, although the CDB lacks them in thousands of matches whose rates already equal the source.
**Change:** `apish-cdb-import.yml` (manual) builds a private batch from the archive and sends it through the existing guarded staged-stats import: dry-run, writer lock, backup, NULL-only write, read-back. A match needs exact names, winner and set scores, at least six equal CDB values and no difference; matches with any conflict are left out.
**Unchanged:** no provider call, no overwritten value, quotas and crons. **Evidence:** offline tests and a read-only rehearsal on the current CDB. **Rollback:** revert PR; each write has its own immutable backup.
