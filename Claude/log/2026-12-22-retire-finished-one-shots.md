# 2026-12-22: ten finished one-shot workflows retired

**Why:** all 165 workflows were checked by last run, result, triggers and references in tbt and
tbt-data. These ten are dated imports, probes and audits that did their job; the last ran on
19 November.

**Change:** the ten definitions, three request markers and one contract test for a removed
workflow are gone. Lists in three other files no longer name them. The ten are listed in
`.github/WORKFLOW_LIFECYCLE.md`.

**Kept on purpose:** `telegram-offer` (owner decision; it also delivers the Admin one-off send),
everything the Admin starts, recovery and rollback tools, reusable importers.
**Unchanged:** predictions, model, CDB data, scripts, crons, provider calls.
**Risk:** an external clock could still call one of them and get 404. None has for 30 days.
**Rollback:** revert the PR.
