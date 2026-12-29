# Morning health recovery (#2222)

The existing external Match Status clock can retry one failed, timed-out or
startup-failed morning check during 06 UTC. Incomplete listings, manual reruns,
cancelled, pending or successful attempts never request another run.
Record aggregate findings in the job summary before issue delivery, validate
issue and label inventories, and alert on zero verified prices when at least
one fixture is upcoming. An empty slate is not a measurable price outage.
No change to prediction filters, publication, storage or provider budgets.

On the first 31 new offline cases 15 failed before and none after. The final
focused suite passed 81 tests and 10 subtests on base 81805c35, including
malformed and multiple response fixtures. No live dispatch or alarm test.
Risk is an extra read-only check after failure and another comment on the
existing alarm if the first delivery succeeded but the job failed later.
Revert this PR to restore the previous dispatch and reporting behavior.

Follow-up for #2222. An unwritable step summary reproduced IsADirectoryError
before issue delivery on d997d2f. Treat only summary I/O failure as a generic
warning. The issue path still propagates failures. With a simulated unwritable
summary the test observes one comment and the expected alarm body without
disclosing the path. Morning and dispatch tests passed locally (139 tests,
10 subtests). Revert this follow-up to restore strict summary writes.
