# Separate research GitHub usage from production collection

Research, offline source integration and private audit jobs that previously used
the collector credential now use `TBT_RESEARCH_GH_TOKEN`, with an explicit
missing-secret failure before the private work. PR-only release audits in shared
CI are included; production/deploy jobs retain their existing bindings. The
workflow triggers, schedules, model, quota and canonical write guards are unchanged.

The repository owner must provide a credential with access only to the
necessary private repository and the permissions required by the existing jobs.
Use a dedicated GitHub account with separate rate limits (not another PAT for the
collector account). Do not merge until the secret is configured and CI is green.

Validation: verify workflow structure, unchanged triggers, secret bindings and
the missing-secret guard, plus targeted offline workflow contracts. Roll back by
reverting this PR if necessary; that restores the prior shared rate-limit risk.
