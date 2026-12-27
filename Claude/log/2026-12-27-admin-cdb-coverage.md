# Private CDB inventory for #2355

The new offline reader produces a private aggregate from the existing
checksum-verified snapshot. It has no provider, publication, canonical write,
UI, cron or deployment path. Keep the report outside the repository. Do not
attach the report to public jobs or issues.

Run with Python 3.11+ and the repository training dependencies.

```sh
PYTHONPATH=api:scripts python scripts/cdb_coverage_inventory.py \
  --history "$PRIVATE_DIR/current" --source "$PRIVATE_DIR/source.json" \
  --out "$PRIVATE_DIR/inventory.json.gz"
```

Use the directory and receipt from scripts/download_stable_cdb.py for the
canonical tbt-data-v1 tag. Optionally pass the independently retained SHA-256
of the previous report as --prior-sha. The same verified manifest can reuse
the full result. A changed partition forces a fresh scan for that year and
a cross-year identity check including the other years. An input or accounting
failure leaves the previous report intact. A method change forces a full scan.

## Reading the aggregate

Each year has groups keyed by tour, tier, discipline, surface and indoor flag.
Group field arrays follow the top-level counts list. Every physical field
has its own denominator. Add numerators and denominators before dividing.
The summary uses the model input allowlist in statistics_gapfill.py for the
ten whole-match fields per player, excluding other aliases and set breakdowns.
Count both_valid on the p2 key once per pair. complete_10 requires all twenty
valid cells in a match, including both break-point sides. No proxy imputation.
Missing means absent key plus explicit null. Numeric zero is valid for counts.
A zero opportunity denominator excludes an undefined fraction. Unsupported
set scope stays unknown. The first and second set results use their actual
periods. A regular third set does not require match tiebreak points. Only a
deciding match tiebreak recorded as a 1–0 third set by the score parser
qualifies. Finished set counts outside a known format are invalid. Player
placeholders cannot confirm a winner. Inconsistent total aliases or more
points won than played invalidate the contradictory counts and leave the
rate's applicability uncertain, even when one total is zero. The field
catalog records type, range and zero semantics using the same rules as
the validator. Populated includes valid and invalid observations.
Conflicting explicit positive numeric provider-event aliases are quarantined
rather than counted as eligible. The alias set matches the paid statistics
selector: agreeing aliases identify one event; conflicting aliases are not
resolved by precedence. A claimed alias shared by another canonical row
fails closed across rows and years; the previous private report is preserved.
Historical non-numeric event duplicate checks remain unchanged.
Nonstandard terminations and doubles are excluded
from completed singles statistics. Row metadata is counted independently.
The catalog includes named historical levels. Unclear level codes stay
unclassified. Provider context and archived market markers measure presence
only. They cannot establish field provenance or pre-match availability.
Unrecognized keys are counted by digest. No player or match values are emitted.

## Tests, risks and rollback

146 targeted tests passed on the prior reviewed revision, including 27
synthetic inventory tests. Follow-up review reproduced both a contradictory
alias counted as eligible and an overlapping alias accepted by precedence.
The isolated follow-up passed the full inventory file: 32/32 synthetic tests
(27 prior + 5 additional parametrized regressions), on the exact prior head
with this patch. No current canonical data was read for that follow-up.
Coverage tests exercise manifest checks, duplicate identities, weighted
denominators, sentinel values, set eligibility, historical labels, privacy,
cache reuse and preservation of the prior result on failure. Counts describe
physical values and eligibility under this methodology. They do not prove
that a source can supply a gap or that predictions improve. Older records
without a reliable level can lower the eligible denominator. Compare reports
only across compatible methods and account for changes in denominator.
Revert this change to remove the standalone reader and its synthetic tests.
