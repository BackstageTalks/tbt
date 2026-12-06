# Primary TennisAPI pilot: private archive least privilege

Run 47648044254 passed spool initialization and all tests, then hit a
GitHub PAT 403 with zero TennisAPI calls. Repository-wide immutable-release
settings require Administration read; the established CDB writer checks the
actual release instead. The owner-side read independently confirmed the
private repository and enabled immutability without changing any settings.

The new workflow checks private destination identity before collecting,
with a preflight-only mode without provider credentials. It verifies
that the actual new prerelease is private, published, and immutable, then
compares both downloaded files with the original bytes. A mutable release
cannot pass even if the repository was configured correctly earlier; the
metadata preflight does not certify future release immutability.

Tests: synthetic GitHub responses, fail-closed redacted errors, workflow
wiring and existing pilot/provider parser tests. No provider calls, secret
changes, or writes to canonical CDB. Rollback: do not dispatch the manual
pilot. Do not copy any staging data outside the private repository.
