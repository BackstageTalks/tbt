# Offline API.SH and TennisRaptor comparison for #2431

Base d7cebeee0f339b0f4dcda3fe1a400898d1d8466a. Verified 41 Git blobs from run 50772208230. Replay locally with PYTHONPATH=api:scripts and run each of scripts/apish_replay.py, scripts/apish_priority.py and scripts/raptor_replay.py with --pages DIR --history DIR. Keep private inputs outside the checkout. No provider calls, staging, CDB writes, model, quota or scheduler changes. Separate the nightly TDA alert step while keeping a failing exit on missed reports.

The current tbt-data-v1 manifest SHA256 was 9053f6dda42ee4572d6d49ec8995359ec18f0da4c6d9d48581fa43cebee72ad9. All 12 history partitions from 2015 through 2026 matched. The comparison also substituted the verified 2026 partition from prewrite 50828761000-1. This approximates the earlier state. Years 2022–24 differ from that older manifest.

## API.SH

The substituted run reproduces 48 collector fields, 587 conflicting matches and 116 duplicates. Current CDB gives 40, 587 and 116. All 587 disputes are with CDB, zero between archived copies. Including denominators brings the CDB conflict count to 589. Overlapping match counts by metric follow.

| Metric | Matches |
|---|---:|
| First / second serve win | 423 / 393 |
| Service / return points won | 272 / 272 |
| Service / return point totals | 22 / 22 |
| Break point serve / return | 109 / 50 |
| Aces / double faults | 103 / 69 |
| Invalid units detected | 0 |

Separately, 1,484 observations lacked identity, orientation or date alignment, 3,500 failed score comparison and 13 were ambiguous. Value differences alone cannot identify the vendor's definition. No tolerance change. Reject conflicting core counts and unknown units. Exclude both sides of disputed break conversions. Only independent ace or double fault counts may survive a partial dispute after six confirmations.

Across the 30 archived history responses (30 original attempts), the batch simulation includes totals and all matched tiers. Completion requires service and return rates and totals for both players. Both filters produced identical results.

| History | Fields | Newly complete | Fields / 100 attempts | Complete / 100 attempts |
|---|---:|---:|---:|---:|
| Earlier approximation | 6446 | 1609 | 21486.67 | 5363.33 |
| Current | 6430 | 1607 | 21433.33 | 5356.67 |

Zero overwrites and zero additional fields on simulated repeat. These are isolated archive proposals. A full multi-run archive may introduce more vetoes. No production readback attributable to this PR.

Main-tour ATP only on current CDB, first archived occurrence credited once after global vetoes. Fifteen first pages contributed 758 fields / 191 completions, versus 56 / 14 from fifteen continuations, ten of which yielded zero. No WTA history sample. The offline ranking discounts recent empty responses and targets both players. Future queue yield remains unverified. The follow-up below wires this planner into the collector.

## Raptor

Main had 26 list pages and four details. Of 2512 ATP challenger listings, 2485 had stats. Four legacy gaps gave 16 fields in the earlier approximation. All 16 agree with the current CDB. All rounds agree, but all four lack a third set in CDB and verified player and edition mappings. B had 10 list pages, 722 WTA challenger listings, 715 with stats, 553 complete and 162 without a unique pair. No B detail. Both branches yield zero strict matches, fields and completions per 100 attempts. Require full identity, score and a remaining gap before considering future detail requests.

## Tests and rollback

67 passed locally with python -m pytest -q tests/test_{apish_priority,apish_replay,raptor_replay,apish_cdb_batch,apish_cdb_pilot,tennis_jobs}.py under Bash and the above PYTHONPATH. Live workflow execution unverified. Revert this PR to restore the previous queue, inline TDA check and remove replay tooling. No data restoration required.

## Follow-up requested by owner — API.SH selection at unchanged cost

The collector now ranks open ATP and WTA main-tour requests together with their respective continuations, independently per account. It prices each distinct match once within a chunk, requires six existing non-total fields and score evidence, includes missing denominators and discounts inherited offsets and consecutive pages without fresh target matches. A descending page bounds the next page by the oldest observed date plus the pairing window. Existing request reservations, limits, payment cooldown and import gates remain unchanged. The two main_tour_proposed counters measure local batch proposals before cross-run checks and readback. They can fall when copies conflict.

Run scripts/apish_budget_replay.py with the same arguments as above and --budget N. Compare only whole archived chunks. The first cursor per player is assumed available, later pages require an observed next_offset. The pool excludes unarchived players and unreturned requests. Selection uses CDB gaps before viewing the selected response. Snapshots can differ from collection-time CDB. Equal response counts approximate equal credits for successful history requests. No WTA yield sample was available.

| ATP archive | Responses selected / available | Old fields → new | Old complete → new |
|---|---:|---:|---:|
| 18–20 Dec pooled | 30 / 89 | 2398 → 3522 | 607 → 889 |
| 50302158474 | 20 / 30 | 1718 → 2242 | 433 → 566 |
| 50471924700 | 19 / 29 | 698 → 952 | 178 → 246 |
| 50608791051 | 20 / 30 | 1268 → 1556 | 321 → 393 |
| 50772208230 current | 20 / 30 | 736 → 810 | 185 → 204 |
| 50772208230 earlier approximation | 20 / 30 | 744 → 818 | 187 → 206 |

The first four comparisons use the same 12 digest-verified prewrite partitions from 50637888797-1. The pooled run compares the original first 30 responses against a wider candidate set, so its improvement is not a forecast. Do not sum overlapping samples. A local transport stub with nightly state 0b62a3f4c80b031ae96775b237171346af3de069 selected 30 distinct names per tour at cap 30. No provider or production write. Live marginal gain awaits scheduled collection and independent readback.

74 local tests passed including tests/test_apish_budget_replay.py. Both collection workflows now run the queue tests. Reverting the follow-up commit restores the original selector. Existing ash_next and seen entries remain compatible and ash_page_yield is ignored by the original code.
