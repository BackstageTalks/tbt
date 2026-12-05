# Aces odds and exact Slovak offer evidence

- Offer table, cards and match detail display a supported price as a number; an exact verified Fortuna SK price alone receives a discreet accessible source mark. Already frozen, internally supported BlinQ Most Aces prices show without a source mark. Unsupported or late prices do not gain verification.
- Offline-only Fortuna research scores each replayed full-match player-aces half-line for the exact player and side. The output is private and is neither wired into publishing nor written by the helper. Player totals do not establish a Most Aces offer; the latter needs distinct matching terms, including ties. No paid calls, CDB writes, publishing, Telegram, historical results, KPI/ROI, training or serving selection change.
- Offline synthetic regressions verify line-specific probabilities, invalid/late inputs and UI distinctions. A real, exact pre-match SK contract and documented access are still required to validate live coverage.
- Rollback: revert this PR without changing any issued/settled record or enabling public archives. Existing strict full-pair archive admission is unchanged.

- C-045: [CI run 47503642568](https://github.com/BackstageTalks/tbt/actions/runs/47503642568/job/145622982245) reproduced a verified PropLine total being hidden for a flat selection. Restore the verified UI price for this established input; retain stricter exact player identity for the Fortuna mark, pre-match/issued cutoffs, and the original Most Aces display-only local fallback. No change to source rows, publication or Results.

- Local C-045 validation: 44 targeted pytest tests, 88 subtests, Node projection and Results equivalence checks passed.

- Exact C-045 code head `2a6239a81723cf30f04d6596fdda042c205f1dc2`: [CI run 47524678944](https://github.com/BackstageTalks/tbt/actions/runs/47524678944/job/145688403019) was observed running before this note update. This notes-only commit is a separate revision and must pass its own required checks. The local frontend JavaScript CI command group also passed.

- C-047 privacy regression only: synthetic per-market rows containing market IDs, option IDs and decimal prices stay in memory, with no files, job summary, stdout, sockets, child processes, or production/CI import. The separate display diff is not in this revision.
- Proof: previous exact C-045 head `6d0f70a6` passed [CI run 47525062822](https://github.com/BackstageTalks/tbt/actions/runs/47525062822/job/145689750499); deploy skipped. Local C-047 privacy-only verification: 46 targeted pytest tests, 88 subtests and the change-log check.

## Addendum (Claude) — display behavior confirmed, no relaxation
- Re-checked the review finding against the PR's own display contract (tests/test_projection_display.cjs). Hiding a player total captured at/after scheduled start or after issue, and hiding a Fortuna total without player identity, is intended safety; a verified flat PropLine total (2.13) is shown. My earlier relaxation (cb04816) broke that contract in CI and is reverted; web/app.js equals the GPT revision c8be1405.
- Local: all tests/*.cjs pass; ace/projection pytest 770 passed.
