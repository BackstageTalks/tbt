# Private per-tip closing receipts

The external Match Status tick dispatches an independent worker with no
provider credentials. It plans T−10 and T−2 for confirmed publications,
waiting until each deadline or reconstructing a missed read from immutable
boards with a strict cutoff. No new paid calls. The underlying supply of
quotes still depends on the existing board collectors. A scheduled read
cannot guarantee a fresh quote. Only receipts in the minute ending at a
target are labelled t_minus_10 or t_minus_2. Older matches are last_known.
A final reconciliation 35 minutes after scheduled start looks back to the
last receipt strictly before start. Exclude any earlier actual start when
settling. Missing, ambiguous and unpriced observations have no CLV.

Store by start, lead and publication fingerprint in the private append-only
data/odds-snapshot/v1/clv journal using the existing lock and independent
readback. No existing matches, predictions, raw boards or public files edited.
Deduplicate by publication hash for analysis. Revert to stop future writes.

29 offline checks passed. Verified the private offer and an existing board
read-only. Production delivery and freshness need a natural clock tick.
