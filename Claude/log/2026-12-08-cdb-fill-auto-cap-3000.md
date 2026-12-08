# cdb-fill auto cap 3000

- Change: lane=auto per-run cap 1000 -> 3000 (workflow, cdb_fill.py) and collector auto cap 600 -> 3000 (download_tennis_history.py). Owner request.
- Unchanged: daily ceiling 14 500, ITF 1 000, 6 req/s, rollover pause 22:07-22:10 UTC, NULL-only writer and lock.
- Evidence: tests/test_cdb_fill.py boundary updated (3001 rejected); BlinQ CI green.
- Risk: a single run can consume up to 3000 requests; shared budget still caps the day.
- Rollback: revert this commit.
