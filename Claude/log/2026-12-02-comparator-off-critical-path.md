# Comparator off the morning critical path (#1974) + morning archive headroom gate (#1945)

**State:** PREPARED (branch/PR only; no dispatch, no production run).

**#1974 change:** the second `build_comparator_artifact.py` run before `prepare_feed.py` (05:03:20–05:10:32 UTC, 432 s, run 46801318871) is replaced by `scripts/verify_comparator_artifact.py`: fresh download of the comparator the main pipeline step already uploaded, bundle-manifest SHA-256 equality, schema, champion version from `tbt-model-production-v1`, `cutoff_utc` = today's UTC midnight, zero-provider contract, required ATP/WTA rank sources, and a build of the serving SQLite index. Only on failure: rebuild (existing script with its own read-back). If the rebuild fails too: `--allow-stale-cutoff` read-back of the same champion's artifact, otherwise an explicit `COMPARATOR_DEGRADED` warning. `prepare_feed.py` now degrades an invalid comparator to `available=false` instead of raising, so the offer is never blocked by it. No read-back is dropped.

**#1945 root cause (log of job 143188177467):** `_optional_allowed` compared lifetime `VmHWM` with a fixed 10 GiB. The mandatory history load alone peaks at 10,518 MiB (03:19:51 UTC), so every optional morning phase was skipped by construction, every morning; the later 13,994 MiB peak (settlement statistics +2.2 GiB, prediction + in-process comparator +1.0 GiB) only made it more visible. **Fix:** `selection_diagnostics` and `paired_capture` (small working set: ~2.5 MB monthly gzip archive) are judged on current `MemAvailable` after `gc` + `malloc_trim`, reserve 1,536 MiB. Heavy phases (challenger load/capture, settlement statistics, frozen/propline/offer shadow) keep the old peak budget. Non-morning runs unchanged.

**Limitation:** the paired cohort still needs challenger predictions; `challenger_load` stays peak-gated (a second full feature replay does not fit safely next to a 14 GiB peak on a 16 GiB runner), so the morning receipt will show the archive persisted with `NO_ACTIVE_CANDIDATE_PREDICTIONS` rather than real pairs. A post-confirmation challenger job is the follow-up.

**Tests:** `tests/test_comparator_off_critical_path.py` (read-back checks, fallback order, degradation, headroom gate), `tests/test_paired_market_shadow.py` (+ observed-peak archive test, gates adjusted), `tests/test_dry_morning_publication.py` (peak case now simulates no headroom). Full `pytest --ignore-glob='tests/browser_*'`: 6,715 passed; 3 failures only from missing `google.api_core` in this sandbox (`test_preproduction_r61.py`, unrelated).

**Estimate:** −432 s rebuild + ~35–45 s read-back (prepare_feed download+index took ~35 s in the same run) ≈ 6.5 min earlier; confirmation 06:15:13 → ~06:08–06:09 Bratislava. Main step still ends 06:03:20, so 06:00 needs further work. Morning archive adds ~10–30 s when headroom allows.

**Risk:** reused artifact is built in-process from the same history/champion (same cutoff rule) instead of a re-download; OOM risk if `MemAvailable` is misreported (reserve 1.5 GiB vs ~150 MiB need).

**Rollback:** revert this PR.

## Codex review #2037 follow-up (2026-12-03)

Merged `origin/claude/c011-confirm-path` (b65152c4) into the branch (merge commit, no conflicts).

- **Optional comparator isolated in `prepare_feed.py`:** the mandatory download is now feed/ledger only (unchanged manifest/checksum verification, fail closed). The comparator is fetched afterwards by `_optional_comparator`: own asset download, SHA-256 vs the same bundle manifest, optional binding to the workflow-verified digest, deploy + index. *Any* exception (download, checksum, JSON, schema, SQLite/IO) degrades with `COMPARATOR_DEGRADED: <reason>` and removes partial serving files; it never re-raises.
- **Bounded `--allow-stale-cutoff`:** cutoff must parse as a timezone-aware UTC midnight, not in the future, at most `STALE_CUTOFF_MAX_AGE_DAYS = 7` days old (policy: one week of same-champion staleness, after which the comparator is dropped instead). Reuse mode also rejects missing/invalid/future cutoffs.
- **Workflow binding:** the comparator step sets `COMPARATOR_VERIFIED_SHA256=none` first; every successful read-back (`--emit-env $GITHUB_ENV`) overwrites it with the exact verified digest. A rebuild is accepted only after a fresh persisted read-back incl. index (`build && verify`). `prepare_feed` serves only byte-identical bytes; `none` publishes the offer without the comparator (`no_verified_comparator`), a swapped asset degrades as `digest_changed_since_readback`. Workflows other than the morning refresh leave the variable unset (manifest checksum only, as before).
- **#1945 headroom uses effective memory:** `_available_mib` = min(host `MemAvailable`, cgroup v2/v1 limit − usage); `max`/no cgroup → host; unreadable cgroup limit/usage or host value → `None` (phase skipped, fail closed).

**Tests (new, `tests/test_comparator_off_critical_path.py`, driving the real `prepare_feed.main()`):** unreadable/schema-invalid/checksum-mismatch/download-error/unlisted comparator and SQLite index failure → feed published, comparator absent, `COMPARATOR_DEGRADED`; mandatory feed/ledger failure still raises; `none` → no comparator download; digest swap between check and pack → degraded; offer feed identical with/without comparator; stale-cutoff matrix (7 d ok, 8 d/future/missing/naive/non-UTC/non-midnight rejected); cgroup cap, unlimited, v1, unknown limit, 1535/1536 MiB reserve boundary. Full `pytest --ignore-glob='tests/browser_*'`: 6,920 passed, 3 failed (same unrelated missing `google.api_core`).

**Not observed:** no dispatch; the 6.5 min saving and archive pairs remain estimates until a real morning run.
Pass the checked digest or none via a pipeline job output. Missing output on refresh/recovery omits the optional comparator. Workflow wiring and artifact validation covered by 56 focused tests.
