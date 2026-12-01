# C-029: deterministic RapidAPI quota tests

- Pin the provider test clock and SQLite ledger wall time independently of CI's run time. Invalid-schema and cap checks use explicit timestamps and check the intended exception text.
- Test the real 17:07–17:09 UTC safety fence on mocked JSON and binary transport and the local SQLite ledger. Verify no reservation/HTTP in the fence and normal reservation at 17:10.
- Production time, runtime code, limits, routes, scheduling and workflow definitions are unchanged. No provider calls.
