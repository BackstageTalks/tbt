# Separate research and production GitHub access

- Migrate the research/offline/audit and lock-validation workflows and eight PR
  CI checks to App installation authentication. No production PAT fallback.
- The owner installs a private GitHub App on BackstageTalks/tbt-data only
  (Contents read/write; Metadata read). In BackstageTalks/tbt configure repository
  Actions variable TBT_RESEARCH_APP_ID with the numeric App ID and Actions secret
  TBT_RESEARCH_APP_PRIVATE_KEY with the PEM. Do not copy the existing PAT.
- The pinned official token action scopes tokens to tbt-data, requests
  read-only contents for shared PR CI and lock parity, and revokes tokens at
  job end. Long jobs mint fresh tokens before GitHub phases/cleanup instead of
  reusing a job-start token indefinitely. Individual phases must fit the
  one-hour credential lifetime or split/re-authenticate before shipping.
- Missing credentials fail closed without contacting the private data repository.
  No trigger, cron, model, quota or writer-guard changes.
- Validation: workflow structure/scope, missing-secret guard, independent
  credential contract, lock coverage and cmp are review gates. No live write
  or claimed installation verification from this change.
- Rollback: revert the PR before enabling related imports; investigate the
  credential separately instead of substituting the production PAT.
