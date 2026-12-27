# Match Charting Project review for #2725

The manual charting-only job verifies the complete pinned CSV set and README
from [The Tennis Abstract Match Charting Project](http://www.tennisabstract.com/charting/meta.html)
by Jeff Sackmann and contributors, [CC BY-NC-SA 4.0](https://creativecommons.org/licenses/by-nc-sa/4.0/).
Non-commercial use only. Preserve attribution and share alike for derivatives.
The reviewed source is `4d704ceefc1348940b5daaab15d8c424ee21d984`.
Keep the legacy enrichment job frozen, including its previous pin.

Only strict mode emits candidate rows. Legacy and alias-only matches measure
coverage under the earlier evidence threshold. Each annual scratch partition
retains every fixture of each candidate pair. Stage hashes bind the proposed
fields and provenance. The existing exact writer and independent readback run
on disposable copies. Only aggregate reports and public manifests can leave CI.

The offline bundle importer sums F/B/Net to derive attacking and error rates.
The linker uses ShotTypes Total. Neither formula can be attributed to each
historical cell, so both fields stay in review. Unknown labels and incomplete
scores can reduce coverage. Never infer an event by dropping a city or tier.

95 focused tests passed locally. Revert this PR to remove the review path.
There is no production write mode. A future import requires Claude review,
separate owner approval of hashes, global cross-repository writer lock,
unchanged baseline, verified rollback backup, full-year exact-stats-only
validation and independent remote readback before lock release. Keep model
signal disabled pending the same walk-forward ablation after any import.

Local dry-run against CDB manifest
`9ad8436526bc24fa27a011408d3f7ce490160e3533364f872fe8d1f975dc0658`
verified 242 matches and 1,953 proposed values across history, including
178 matches and 1,443 values in 2021–2026. Independent scratch readback
checked 13,713 candidate rows with zero overwrites and zero replay delta.
No CDB or training publication, workflow dispatch or paid calls.
