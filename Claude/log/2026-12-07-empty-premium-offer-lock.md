# Do not lock an empty confirmed morning offer

- Successful sealing does not itself issue a TOP, VALUE or ACES pick. An empty premium snapshot (including PRIME-only) now allows the first legitimate premium offer. A nonempty confirmed premium snapshot and an issued current-day premium ledger still lock additions.
- The 7 Dec production feed recorded 5 TOP candidates lost at the post-confirmation freeze, not at the start cutoff. The legacy wrong-day ledger attribution was fixed separately in #2181. Its corrected, PRIME-only confirmed snapshot must not re-freeze first issuance.
- Regression exercises the actual snapshot builder and carry-forward path, with an already-started candidate still rejected. No change to model, quote, time/cutoff, or Telegram reservation guards. Roll back by reverting the commit.
