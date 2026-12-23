# 2026-12-23: four finished importers retired

**Why:** their last real imports were between 7 October and 15 November, yet every PR touching a
shared CDB script still started their dry runs (7 to 12 minutes each). Owner approved.
**Change:** the four workflows, their four request markers and one test that only read a removed
workflow are gone. Lists in three other files no longer name them, and the row-floor inventory test expects three users instead of four.
**Unchanged:** imported CDB data, scripts and their tests, predictions, model, crons, provider calls.
**Evidence:** full local suite (`pytest tests --ignore=tests/legacy`): 8,606 passed, 1 skipped, 0 failed. References were
searched in tbt and tbt-data. Not verified: the saving on a real PR.
**Risk:** repeating one of these imports needs the workflow restored first.
**Rollback:** revert the PR.
