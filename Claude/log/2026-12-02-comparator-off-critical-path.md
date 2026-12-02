# Comparator off the morning critical path (#1974) + morning archive headroom gate (#1945)

**State:** PREPARED (branch/PR only; no dispatch, no production run).

**#1974 change:** the second `build_comparator_artifact.py` run before `prepare_feed.py` (05:03:20–05:10:32 UTC, 432 s, run 46801318871) is replaced by `scripts/verify_comparator_artifact.py`: fresh download of the comparator the main pipeline step already uploaded, bundle-manifest SHA-256 equality, schema, champion version from `tbt-model-production-v1`, `cutoff_utc` = today's UTC midnight, zero-provider contract, required ATP/WTA rank sources, and a build of the serving SQLite index. Only on failure: rebuild (existing script with its own read-back). If the rebuild fails too: `--allow-stale-cutoff` read-back of the same champion's artifact, otherwise an explicit `COMPARATOR_DEGRADED` warning. `prepare_feed.py` now degrades an invalid comparator to `available=false` instead of raising, so the offer is never blocked by it. No read-back is dropped.

**#1945 root cause (log of job 143188177467):** `_optional_allowed` compared lifetime `VmHWM` with a fixed 10 GiB. The mandatory history load alone peaks at 10,518 MiB (03:19:51 UTC), so every optional morning phase was skipped by construction, every morning; the later 13,994 MiB peak (settlement statistics +2.2 GiB, prediction + in-process comparator +1.0 GiB) only made it more visible. **Fix:** `selection_diagnostics` and `paired_capture` (small working set: ~2.5 MB monthly gzip archive) are judged on current `MemAvailable` after `gc` + `malloc_trim`, reserve 1,536 MiB. Heavy phases (challenger load/capture, settlement statistics, frozen/propline/offer shadow) keep the old peak budget. Non-morning runs unchanged.

**Limitation:** the paired cohort still needs challenger predictions; `challenger_load` stays peak-gated (a second full feature replay does not fit safely next to a 14 GiB peak on a 16 GiB runner), so the morning receipt will show the archive persisted with `NO_ACTIVE_CANDIDATE_PREDICTIONS` rather than real pairs. A post-confirmation challenger job is the follow-up.

**Tests:** `tests/test_comparator_off_critical_path.py` (read-back checks, fallback order, degradation, headroom gate), `tests/test_paired_market_shadow.py` (+ observed-peak archive test, gates adjusted), `tests/test_dry_morning_publication.py` (peak case now simulates no headroom). Full `pytest --ignore-glob='tests/browser_*'`: 6,715 passed; 3 failures only from missing `google.api_core` in this sandbox (`test_preproduction_r61.py`, unrelated).

**Estimate:** −432 s rebuild + ~35–45 s read-back (prepare_feed download+index took ~35 s in the same run) ≈ 6.5 min earlier; confirmation 06:15:13 → ~06:08–06:09 Bratislava. Main step still ends 06:03:20, so 06:00 needs further work. Morning archive adds ~10–30 s when headroom allows.

**Risk:** reused artifact is built in-process from the same history/champion (same cutoff rule) instead of a re-download; OOM risk if `MemAvailable` is misreported (reserve 1.5 GiB vs ~150 MiB need).

**Rollback:** revert this PR.
