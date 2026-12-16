# Lazy admin staging
Split before optimization/stamping on CI, data and UI hotfix paths. Keep profile icon and published telegram flags shared. Account role and route gate the UI module. API authorization remains server-side. No design, feed, model or CDB changes.
Local Chrome fixture with real insight-media and synthetic roles and quota response: guest/Legend 0 of four admin assets, admin API 4/4. Gzip app.js 297829 -> 188706 bytes before whitespace optimization. AST scope comparison found no new unresolved identifiers. 25 pytest checks passed (split, deploy contract and quotas), CSV Node contract passed. No live performance claim.
Risk: shared binding list needs updating if the panel gains new dependencies. Common styles and auth helpers still shared. Rollback by reverting staging change and rebuilding.


Review #2409 · Rebased on 594139874. Correct Slovak loader strings and exercise guest requests and all admin tabs in isolated Chromium. CI pending on this revision. Risk: integration regressions. Rollback: restore 75b9de15cefdf55760fd2a5625b234c87f250802 after checking branch head.
