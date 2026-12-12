# Matchstat: keep payload of the last allowed free call

- Codex review on #2248 (P2): with reserve 0, a successful response reporting remaining 0 was discarded by the post-response check.
- Small-plan hosts (explicit provider_reserve) now return the already-paid response; the pre-request check still blocks any further call. Paid/shared hosts unchanged.
- Test with the real adapter + mock transport: payload kept, 2nd call blocked, 1 HTTP request. Rollback: revert PR.
