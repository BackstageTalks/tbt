# Compact refresh: release unused native history buffers

**PREPARED; not merged or deployed.** Base `3f151cc203bf2457ac69c4ab6819894c94b875e4`. The operator's memory task follows #2662 (run `51553521990`: history loaded RSS 9559 MiB, peak 10074 MiB; doubles peak 12152 MiB). No source data, prediction rules, champion, training, schedules, secrets, or provider requests changed.

## Change
- `load_partitions` opt-in releases unused Arrow buffers after each successful annual partition, once the temporary DataFrame is gone; guarded Linux glibc `malloc_trim(0)` is optional. No records or nested dictionaries are shared/modified. Missing allocator support is a no-op; errors from the actual history read still fail closed.
- `pipeline.py` enables it only for the existing compact morning refresh and current-refresh, not train/backtest. `data.yml` selects the Arrow system allocator only for those same Python subprocesses, before imports; the rest of the workflow and schedules are unchanged.

## Evidence
- Pinned NumPy 2.4.6, pandas 2.3.3, PyArrow 21.0.0. `python -m pytest -q tests/test_history_offer_equivalence.py tests/test_history_backfill.py tests/test_morning_refresh_provider_deadline.py tests/test_production_preflight_contract.py tests/test_operational_audit_gates.py tests/test_workflow_security_audit_20261103.py`: 37 passed; `ARROW_DEFAULT_MEMORY_POOL=system python -m pytest -q tests/test_history_offer_equivalence.py`: 5 passed. No provider calls. Both exact ordered dataclass equality and byte-identical offer feed regression; default release off, opt-in per year, unavailable Arrow pool/non-Linux/missing glibc symbol and the actual isolated Bash mode block exercised.
- Separate fresh processes, exactly the same 225,000 **synthetic** rows in 3 annual parquet partitions; baseline (default mimalloc, release off) and candidate. RSS after load / lifetime peak / elapsed load seconds (digest after measurement):

| Variant | RSS MiB | Peak MiB | Seconds |
|---|---:|---:|---:|
| baseline 1 | 1231.0 | 1254.1 | 13.834 |
| baseline 2 | 1206.7 | 1228.9 | 13.266 |
| mimalloc + release 1 | 1122.6 | 1236.3 | 13.532 |
| mimalloc + release 2 | 1125.8 | 1213.1 | 13.361 |
| system + release 1 | 1039.6 | 1070.8 | 14.472 |
| system + release 2 | 1000.1 | 1033.8 | 15.075 |

Candidate mean peak 1052.3 MiB versus 1241.5 MiB (-15.2%), RSS 1019.9 vs 1218.9 MiB (-16.3%), load 14.77 vs 13.55 s (+9.0%). All six 225,000-record digests match `a4ab3b0b487e0a9c6cc52fd98c3ac48e8a70453594d93256fa867400fefd8ccc`. Synthetic input generation and comparison are private/offline, no production data disclosed. This is not a full pipeline benchmark.

## Measured on the current CDB (Claude, 24 December 13:20)
Read-only copy of the release partitions 2024 to 2026, 299,233 records, two fresh processes per variant, compact load:

| Variant | RSS MiB | Peak MiB | Seconds |
|---|---:|---:|---:|
| baseline | 5493 / 5478 | 5506 / 5492 | 52.7 / 46.6 |
| system + release | 3249 / 3275 | 3883 / 3950 | 51.6 / 44.9 |

Peak -29 %, RSS -41 %, no slower, identical digest of all ordered records. The whole refresh is measured by its own memory checkpoints in the first run after the merge.
The allocator is exported before one shared pipeline call, because an older test reads that block of the workflow up to the call.

## Risk, rollback, acceptance gate
Native memory pooling/fragmentation and run time depend on the real corpus and allocator. No claim that the 13 GiB guard is met: current CDB binary assets were not available to the verifier, and an older authorized archive could not be downloaded because it exceeds the connector size limit. **Keep draft until Claude independently measures both variants on identical current read-only 2024–2026/full frozen inputs (including peak entire refresh and offer equivalence); confirm the time and headroom after the planned history increase.** No manual live provider workflow is needed. Roll back by reverting this one commit; no persisted data format, model, or state migration.
