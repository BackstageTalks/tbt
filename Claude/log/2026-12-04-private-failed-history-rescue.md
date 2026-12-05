# Route failed-history recovery to private storage

- Replace the failed-checkpoint public history archive (Actions artifact on the public `tbt` repo) with a private recovery release in `BackstageTalks/tbt-data` under a distinct non-canonical tag (`blinq-history-recovery-<run>-<attempt>`, prerelease, not latest). Exact repository and current PRIVATE visibility are checked before any bytes are sent. No public fallback.
- A fresh download is verified against the original SHA-256 manifest. No canonical CDB update; model, budgets and timing unchanged. No workflow consumed the old artifact, and ReleaseStore reads only explicit tags, so the new tags cannot be mistaken for canonical data.
- Tests: exact private path, public destination refused, symlink refused, corrupt readback fails, empty runner uploads nothing. The workflow pin-count contract is updated (upload-artifact 18 → 17).
- Patch drafted by GPT, reviewed and landed by Claude.
- Rollback: do not restore the public artifact. To contain, disable only this step while the private transport is repaired.
- Follow-up: recovery releases accumulate; prune manually after a successful rerun.
