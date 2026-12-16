# Admin API cards
Two entries after Matchstat reuse the authenticated panel and existing renewal settings.
Baseline 12 pools, expected 14. Configured monthly plan 1000 per source.
Offline fixture with mocked storage verified missing samples,
130/1000 ASH and 201/1000 Raptor usage, expired Raptor balance.
Node syntax check passed. Component screenshots use fixture data and shell styles.
Provider samples must be supplied separately. No telemetry publisher changes.
No production measurements, new provider requests, scheduler or CDB changes.
Risk: plan changes need reconciliation. Roll back by reverting the PR.


Review #2409 · Rebased on 594139874. Remove daily targets and the one-off preview workflow. Verify policy units and absence of daily caps. Public plans: https://api.sh/pricing and https://rapidapi.com/b44lr4/api/tennisraptor-data-api/pricing . Account-specific balances remain unknown without observations. CI pending on this revision. Risk: integration regressions. Rollback: restore bf0a55ecfb8c0f913f6bd73f7cc6bdbc1647a82a after checking branch head.
