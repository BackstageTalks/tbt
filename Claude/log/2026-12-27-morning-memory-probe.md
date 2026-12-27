# Morning memory diagnostic (27 December 2026)

Scope: #2224 follow-up after #2689. This change is telemetry only, not a memory optimization or proof of the production target.

* Narrow runtime diff: 31 fixed phase samples around the full history refresh, provider index/discovery and identity merge, partition write and bundle upload, champion prediction/comparator, reconciliation, serving/market selection and candidate archive.
* Only the existing MORNING_REFRESH=true path emits a fixed phase label, current process VmRSS and VmHWM in KiB. No record values, IDs, provider response, file paths, credentials, or raw exceptions. No garbage collection, allocator trim, model/data/threshold/schedule/provider changes. Existing budget gate remains exactly unchanged.
* The probe returns immediately when disabled and diagnostic failures are best-effort, never changing the underlying operation/failure decisions.
* Exact public base: 4e206a4451916c0fb923eb2b3c71b51389af0796. Independently stripping only new probe helper and standalone calls yields exact original whole-module AST. Unified telemetry patch SHA-256: 43693002c2130f5c2faabbc815b23470e1070866e7584626a535c33025d1d6ac.
* Offline: five synthetic tests passed (including six success/failure refresh traces with identical side-effect order and arguments); independent exact-base verification also 5/5. No provider calls, private data or actual production run in offline testing.
* Standard repository CI remains unchanged, including existing scoped read-only private diagnostics and output suppression. The suppression helper is not a security sandbox; this reviewed diff does not modify credentials, CI, audit scripts, or private-data channels.
* Owner approval and normal independent review/CI are required before merge/deploy. Observe the next externally scheduled full natural morning run; trace exact allocation intervals and retain existing target <=10,240 MiB observed peak, zero memory-budget skips, publication by 05:45 Europe/Bratislava. Do not equate lighter hourly refresh with a full morning or claim completion from telemetry alone.

Rollback: revert this isolated commit; no persisted data format or production behavior changes.
