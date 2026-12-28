# Matchstat: two more subscription keys

- **Change:** the Matchstat collector and the weekly ranking read also `RAPIDAPI_KEY_HBTBT` and `RAPIDAPI_KEY_TTTBT`, after the seven existing keys. Each has its own quota row in Admin. The API.SH account list is now separate, so it gets no new rows.
- **Basis:** the owner states the provider approved the use of several accounts.
- **Limits:** still 50 calls per key and run, at most 450 for nine keys. A blank, duplicate, rejected or exhausted key is skipped as before.
- **Unchanged:** CDB write path, paid TennisAPI budget, schedule, model, offer.
- **Test evidence:** full suite 9,665 passed with one outdated total in the cap test (350 calls for seven keys), corrected to 450; the related files then passed, 356 tests. No live provider call was made.
- **Risk:** whether each new key is subscribed to the Tennis API is visible only in the first real run; an unsubscribed key costs one refused call per run.
- **Rollback:** revert the PR.
