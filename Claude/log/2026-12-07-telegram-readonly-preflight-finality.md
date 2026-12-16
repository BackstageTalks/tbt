# Preserve a sealed Telegram offer after a read-only rejected deploy

- A later data deploy failed in the local snapshot preflight. Its issuance-evidence write, Azure upload and confirmation were all skipped. The prior confirmed live snapshot remained authoritative.
- The private Telegram finality check now distinguishes that exact no-write rejection from a failed, active or ambiguous publisher. Unknown step metadata or any possible mutation still blocks. The separate live-deployment verifier is unchanged.
- Tests reproduce the interleaving and verify that missing or non-skipped write evidence still blocks. No data rewrite, direct Telegram send, or relaxation of start/odds/duplicate guards. Roll back by reverting this commit.


Review #2409 · Rebased on 594139874. Retain focused regression tests and recheck current main integration. CI pending on this revision. Risk: integration regressions. Rollback: restore 191306c9ea2a0a56516b65fe4da8675bbd9b5102 after checking branch head.
