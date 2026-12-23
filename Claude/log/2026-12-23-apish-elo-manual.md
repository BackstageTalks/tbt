# API.SH Elo snapshot: manual only

- **Why:** both runs (49676462076, 51125810061) failed the same way: the source returns 100 players per tour without an update date, and the check rightly refuses that. A weekly run can only fail and spend two credits.
- **Change:** the weekly schedule is removed; the manual run, script and tests stay.
- **Unchanged:** predictions, CDB, offer, other API.SH jobs.
- **Evidence:** `tests/test_apish_reference_snapshot.py`. **Rollback:** revert the PR.
