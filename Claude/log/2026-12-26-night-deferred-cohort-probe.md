# Night auto-fill: diversify the same deferred discovery budget

**State:** PREPARED, not a production change.

- The night statistics-first parent previously inherited the ordinary order's
  first deferred event-day groups. In a completed evening auto-fill, the entire
  bounded deferred sample came from a single tour/year, despite other eligible
  cohorts. This is a skew in the shared queue, not proof of failure of the new
  night schedule.
- For the ordinary night parent only, rotate the existing 20 discoveries across
  eligible tour/year cohorts (regular before ITF, recent year first within each
  cycle) and across event days within each cohort. Prefer less-tested event days
  when tied by cohort; no new marker, paid request or permanent exclusion is
  introduced for deferred rows. An observed positive response releases only
  that exact event day, as before. Ordinary candidates keep their original order.
- Explicit calendar backfill, daytime and the verified statistics-only child use
  the unchanged legacy ordering. Calendar fallback, 3000 allocation ceiling,
  existing quota/RPS/ITF/time guards, calendar reserve, writer lock, checkpoints,
  NULL-only writes, and readback are unchanged. The full download report gains
  aggregate per-cohort *yielded discovery* counts, not a claim of paid calls or
  recovered fields.
- 179 offline tests passed (empty-event ordering, exact construction and
  handover, downloader, budget, ITF, calendar and night child). Four new tests
  fail against the previous implementation. No production/provider requests.
- Risk: broader sampling may still yield no statistics. The gain must be measured
  during a natural night run using its paid-call and verified CDB readback
  receipts. Rollback: revert this isolated commit; no schema or migration.
