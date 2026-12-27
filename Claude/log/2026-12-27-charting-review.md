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

## Follow-up to review 6522462314

Compared with 0c9a11acf7ed6d8f083f44d65127dea2dc253f23 on the same manifest
and pins above. Each cell gives ready matches / missing detail values.

| Year | Before | Only 1e-6 | With 83 pairs and city score guard |
| --- | ---: | ---: | ---: |
| 2021 | 21 / 168 | 39 / 240 | 66 / 404 |
| 2022 | 25 / 197 | 64 / 353 | 119 / 657 |
| 2023 | 68 / 566 | 72 / 582 | 127 / 982 |
| 2024 | 9 / 72 | 15 / 96 | 45 / 294 |
| 2025 | 11 / 88 | 19 / 120 | 57 / 344 |
| 2026 | 44 / 352 | 56 / 400 | 212 / 1576 |
| 2021–2026 | 178 / 1443 | 265 / 1791 | 626 / 4257 |
| Full history | 242 / 1953 | 421 / 2669 | 781 / 5131 |

The rounding fix alone recovered 87 matches in 2021–2026. With the new
identity rules, 196 of 626 need this tolerance. All 59 ATP and 24 WTA
directional pairs reproduced the review's individual counts before the
city gate. Of 401 potential additions, 364 passed. The same guard excludes
three otherwise eligible rows from the 265, including one previously staged
2021 Montreal match with derived set games. Require exact_set_games when
either label alone is Paris, London, Toronto or Montreal. Never infer a
score for this gate. Other prior proposals retained identical values.

Local scratch readback checked 13,907 candidate rows with zero overwrites
and zero replay delta. No new serve/return quality-ready matches.
All 226 focused charting, offline and writer coverage tests passed locally.
