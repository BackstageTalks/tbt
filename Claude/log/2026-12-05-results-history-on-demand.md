# Load Results history only when requested

- Predictions keeps its delayed one-day Results preview. It no longer preloads 30-day and full Results or starts an archive refresh when a new Results snapshot arrives. Results refreshes the selected scope on entry or while open. Stats/Admin retain their existing full-history behavior.
- Scoped responses are still snapshot/entitlement checked; a successful smaller read resets wider stale readiness. KPI formulas, published data, admin access settings and loader art are unchanged.
- Local proof: Node syntax and frontend runtime contracts (including cold/stale/locked navigation and scoped receipt handling); 16 paging/bootstrap Python tests passed. Updated Chromium test asserts cold mobile and desktop request scopes and no speculative archive refresh. Hosted Chromium still required.
- Rollback: revert this frontend change. No migration, data write or configuration change.


Review #2409 · Rebased on 594139874. Recheck on-demand history loading against current Results pagination. CI pending on this revision. Risk: integration regressions. Rollback: restore 09f9b70e7ac2dad2cee9321dbaa17811effcab85 after checking branch head.
