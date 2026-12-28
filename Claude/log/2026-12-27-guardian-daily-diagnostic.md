# Daily quality diagnostic

Read-only schedule/ledger proxy and distinct descriptive same-version temporal comparison. Strict authority and CLV remain unmeasured absent independently verified inputs. Reuse morning post-settlement local ledger; the entire daily step is default off and requires a separate owner-approved variable and existing scoped credential before ledger access. A 160-second soft / 3-minute hard timeout bounds the optional step; failures warn without blocking the existing pipeline. Fixed public status only. No provider, model, filter, KPI, scheduler, CDB or canonical release changes. Full private Guardian research remains private; not included here.

Guardian regression covers the production ledger canonical ID and #2740 moved-start policy; fixed zero-admission warning and explicit empty prior window/temporal NOT_MEASURED. Shared identity and timing code unchanged.

Correction after review: a tip must be issued before the current, the snapshot and the first announced start (`min(scheduled, current, original)` in the shared shadow collector). The zero-admission warning now counts only publications and rows of the report window, so an older admitted row cannot hide it.

- Test evidence: 35 focused tests pass; the two new regressions fail on the previous head. A read-only replay of the private ledger stays ORIENTATIVE_ONLY and drops the few tips issued after the first announced start.
- Risk: low. The daily blend shadow report uses the same collector, so its counts can fall slightly. No model, offer, publication or CDB change. The daily step stays off until the owner sets its variable.
- Rollback: unset the variable to stop the step, or revert this commit.
