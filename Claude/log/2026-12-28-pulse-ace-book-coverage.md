# A4: bookmaker ace-market coverage, offline only

- Explicitly opt-in local reader of existing Pulse six-run offer archives, no network/collection/workflow/DB write, no publication or model changes.
- Aggregate distinct native events per book and tour for winner, player aces, most aces, double faults; valid active full-time stored choices only. First observed lead to scheduled start, event-level vs end-of-archive timestamp distinguished; malformed/conflicting native identities excluded.
- Cross-book overlap requires exact two-name normalization, tour, start tolerance and mutual uniqueness. Report conditional union bounds and strict corroboration only, not a fuzzy-name/exact-union claim; if identity remains ambiguous choose no bookmaker based on that comparison. Output never includes player names, event IDs, prices or source paths.
- Six synthetic tests pass, including the actual CLI with gzip, explicit opt-in, ambiguous pairs and archive-end provenance. No real United Cup archive exists in this measurement yet. Use the existing six natural paid-key runs per day during the first week, no additional call; verify archive completeness, then report actual aggregate coverage and compare with winners before choosing the free-key pair.
- The switch is the CLI `--measure`; off does not read files. Rollback: don't invoke this standalone reader.
