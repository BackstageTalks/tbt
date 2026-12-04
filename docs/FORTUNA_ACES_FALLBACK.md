# Fortuna SK player-aces fallback

## Purpose and priority

Fortuna fills an exact, unpriced player Aces Over/Under contract after the
existing Tennis API Pro, live PropLine and PropLine archive paths. The model
still selects the fixture and player. An explicit model line and side stay
unchanged; otherwise the existing local O/U contract is used. A complete
Fortuna pair must offer that exact contract. The statistical fallback remains
available when the bookmaker has no eligible quote.

This change does not train or promote a model, alter historical picks, import
canonical match statistics, replace PropLine, or generate an Over/Under quote
from a one-sided N+ price. Most Aces, match totals, set props and fantasy prices
are outside this fallback.

## Capture and source evidence

`scripts/fortuna_aces_capture.py` uses an isolated anonymous Playwright Chromium
session on the public `www.ifortuna.sk/stavkovanie/tenis` pages. It follows only
observed tennis links, including Challenger and WTA 125. Outright links are
excluded. Navigation uses the observed URL; only ace-market headings may be
expanded, never price buttons or betslip controls.

The previous collector excluded Challenger/WTA 125. A live public DOM check
around 2026-11-29 23:00 UTC confirmed these categories and the existing source
selectors. Two inspected next-day matches had game/set markets but no ace
markets. This is a parser/source-shape observation, not proof of general ace
coverage. Historical November 11 diagnostics contained six real player O/U
pairs but lacked complete replayable evidence; they are not publication inputs.

The source clock is Europe/Bratislava, with a 06:00 betting-day boundary. Only
full unambiguous timestamps are accepted. Responsive partial date/time nodes
and countdowns are not treated as independent timestamps. Both capture and
attachment must precede the source start and the model fixture start.

Each event retains the full public rendered HTML, gzip/base64 encoded, and its
SHA-256. The reader independently decompresses within a five-megabyte limit,
verifies the digest, replays the parser and compares the native event identity,
both participants, timestamp, market labels and all O/U pairs. Compressed
evidence stays in the private archive; the public card contains only compact
quote provenance.

The collector and archive reader share hard bounds of 200 detail navigations,
12 linked category navigations and one index navigation (213 total). Capture
defaults to a five-minute deadline; next-day workflow runs may use ten minutes.
An explicit HTTP 403 or 429 stops collection without retrying. `provider_requests`
counts **top-level page navigations**, not automatic browser subrequests. No
paid Tennis API or PropLine requests are made. A shell, blocked source or
partial scan is different from a successfully rendered empty category or a
valid match without an ace market. Partial scans never supply publication
quotes.

The collector counts a dedicated finished-match page as covered without
requiring market cards. A loaded detail with labeled non-ace markets and no
start time is counted separately and cannot supply a quote. A missing time
with any ace label, ambiguous time, or missing market cards still makes
coverage unavailable. Workflow logs include counts by failure reason.
The raw capture and its detail inventory stay in the private archive.

## Archive and reader

`scripts/archive_fortuna_aces.py` stores exact UTF-8 report bytes only in:

```
BackstageTalks/tbt-data
research/fortuna-aces/YYYY-MM-DD/fortuna-YYYYMMDDHHMMSSffffffZ-RUNID-ATTEMPT.json
```

The filename clock is the UTC completion time, falling back to capture time
only for failure reports without a completion field. Actual observation time,
not Actions run ID, determines which archive is latest. Rerunning an older run
cannot hide a newer negative observation behind a larger historical run ID.

Writes are create-only, followed by independent Contents/Git blob read-back
and exact byte/hash verification. Existing equal bytes are an idempotent no-op;
conflicting bytes are never overwritten. Both empty and unavailable reports
are retained. The reader uses only the latest report and never searches back
for an older positive price after an empty, invalid or failed observation.
The filename timestamp must agree with the report. No release assets or CDB
partitions are written.

`scripts/fortuna_aces_quotes.py` requires schema 2, the correct betting day,
reconciled navigation counts, zero paid calls/writes, complete error-free
coverage and captures no more than 24 hours old. Matching uses both player
names, distinct canonical player IDs, a 30-minute maximum start difference and
one-to-one matching on both sides. Ambiguity, missing sides, duplicate markets,
reused option IDs, different lines and already-started matches are rejected.

## Publication and display

The fallback attaches only to an unpriced, unissued `aces` card. Existing API
prices, issued cards and published history are retained. The current minimum
price and legacy 2.00 exclusion are unchanged.

The Python publication guard and JavaScript presentation guard agree on
`fortuna_sk`, provider 4, `Fortuna SK`, native event/market/option IDs, a complete
pair, the selected price, source URL/hash, and pre-start capture evidence.
Publication snapshots retain the full compact provenance. Restoration uses
the issued provenance even if a later quote has the same numeric odds.

An archived observation is not a guarantee that the same price is still
available at publication time. The original capture time is retained; no
fresh/live timestamp is fabricated.

## Existing automation

The reusable `.github/workflows/fortuna-aces.yml` is called by:

- the existing `propline-evening-odds.yml` evening clock, alongside PropLine;
- the existing `morning-refresh.yml` clock, before its supervised refresh.

There is no new native cron and no second subscriber to the legacy
`blinq-fortuna-evening-odds-tick` dispatch. The morning capture requests today's
betting day, including an explicit same-day option for late recovery. The
outer job timeout is eight minutes for same-day and 14 minutes for next-day. Both callers set `optional: true`:
an unavailable optional provider must not turn a successful morning wrapper
into a failed run and accidentally defeat its once-per-day paid-refresh guard.
Source failures still produce diagnostics and, where the archive is reachable,
a negative snapshot; the morning selection continues.

A standalone manual or scoped main-branch source-code push runs a nonoptional
capture to make source/archive failures visible. The existing private-data
GitHub credential is reused. No new provider credential is required.

## Verification

Offline tests cover parsing, live DOM shape, source replay, adversarial prices
and identity, collection accounting, immutable archival read-back, late rerun
ordering, morning failure isolation, Python/JavaScript parity, and the ordinary
publication/confirmation/restoration path. Synthetic fixtures are deliberately
labelled and are not live bookmaker coverage evidence.

Completion of a real capture, private archive read-back, a positive eligible
pair and actual use on a new matching morning card are separate operational
milestones. A green offline test or merge alone proves none of those outcomes.
