# Aces odds and exact Slovak offer evidence

- Offer table, cards and match detail display a supported price as a number; an exact verified Fortuna SK price alone receives a discreet accessible source mark. Already frozen, internally supported BlinQ Most Aces prices show without a source mark. Unsupported or late prices do not gain verification.
- Offline-only Fortuna research scores each replayed full-match player-aces half-line for the exact player and side. The output is private and is neither wired into publishing nor written by the helper. Player totals do not establish a Most Aces offer; the latter needs distinct matching terms, including ties. No paid calls, CDB writes, publishing, Telegram, historical results, KPI/ROI, training or serving selection change.
- Offline synthetic regressions verify line-specific probabilities, invalid/late inputs and UI distinctions. A real, exact pre-match SK contract and documented access are still required to validate live coverage.
- Rollback: revert this PR without changing any issued/settled record or enabling public archives. Existing strict full-pair archive admission is unchanged.

- C-045: [CI run 47503642568](https://github.com/BackstageTalks/tbt/actions/runs/47503642568/job/145622982245) reproduced a verified PropLine total being hidden for a flat selection. Restore the verified UI price for this established input; retain stricter exact player identity for the Fortuna mark, pre-match/issued cutoffs, and the original Most Aces display-only local fallback. No change to source rows, publication or Results.

- Local C-045 validation: 44 targeted pytest tests, 88 subtests, Node projection and Results equivalence checks passed.
