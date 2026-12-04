# Winner odds: pair by market-level provenance

- Real `/event/{id}/odds` response (event 14232981): one `Full time` market with `sourceId`/`fid` 178243793 and two choices whose own `sourceId` differs per side (1223181719 / 1223181728). The walker yields choices only, so #2085 grouped by these selection ids and rejected a single-book pair as SOURCE_CONFLICT.
- Fix: `_container_sources` maps each choice to its market container's `sourceId`/`fid`; that is the provenance key and reported `source_id`. Flat rows without a container keep the old row-level behaviour; two different market sources are still never mixed.
- Tests: the real shape pairs 1.73 / 2.10 (fails on main, passes here), mixed market sources still conflict, flat rows unchanged. Full suite green except 3 local-env r61 import failures.
- Effect: fewer odds pairs discarded, so fewer repeat odds calls. Rollback: revert this PR.

## Addendum — Codex review P1
- `winner_markets()` (native_winner.py) rebuilt each market with only `marketName`/`choices`, dropping `sourceId`/`fid`, so the production path `extract_match_winner_odds()` still hit SOURCE_CONFLICT. The normalized market now keeps `sourceId`/`fid`.
- New regression test goes through `extract_match_winner_odds()` (fails without the native_winner change, passes with it).
