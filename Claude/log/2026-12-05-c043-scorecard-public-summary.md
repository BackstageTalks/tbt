# C-043 — Allowlisted scorecard job summary (follow-up to #2096)

- Public GitHub step summary: fixed TOP/VALUE/LOCKS and 7d/30d/all labels, plus only n, hit rate, Wilson 95% interval and ROI. Missing estimates render as an em dash. No per-outcome counts, status, timestamps, diagnostics, raw evidence, or artifact.
- Generate separate private/detailed and public/allowlisted Markdown in a 0700 runner directory. The step appends only the allowlisted file and suppresses raw process logs, then removes all temporary reports on success or failure. Existing blend monitor, criterion policy and published/settled evidence semantics are unchanged.
- Local proof: 39 scorecard/security tests, including actual workflow Bash for synthetic success/failure, exact output columns, injected private fields, rejection of non-numeric data in allowlisted slots, and temp cleanup. Prior #2096 revision `91fc38b` passed [CI 47513203978](https://github.com/BackstageTalks/tbt/actions/runs/47513203978/job/145652974689): 7122 pytest passed, 3 skipped, 1 warning; deploy skipped. This is base evidence, not CI for C-043.
- Risk and rollback: fewer public details by design; a failed manifest or invalid metric produces only a generic warning. Revert C-043 to restore generic-only public summaries; no changes to ledger data or provider usage.

- C-042 hosted CI on code head `72cdedbf613fdbddf5427a0aef228ec4bc232721`: [run 47515006701](https://github.com/BackstageTalks/tbt/actions/runs/47515006701) passed the full backend pytest and real-browser checks. This entry is documentation-only; exact-head checks remain required after the note update.

- C-045: the stack base is unchanged here; the separate retarget to main is not in this commit. Suppress every numeric cell, including the sample size, below five observations in the public job summary. Private/detailed scorecard and all existing decision rules remain unchanged. Offline tests cover n=0–5, invalid public metrics, the executed workflow step and cleanup.

- Local C-045 validation: 27 focused pytest tests passed, including the workflow security audit and scorecard regressions.

- Exact C-045 code head `44e30cb0464aa205b2419ed6ab26394a87bd1a82`: [CI run 47524705781](https://github.com/BackstageTalks/tbt/actions/runs/47524705781/job/145688501068) was observed running before this note update. This notes-only commit is a separate revision and must pass its own required checks. Exact code-head [lock-contract check 47524705765](https://github.com/BackstageTalks/tbt/actions/runs/47524705765) passed.
