# 2026-12-16 – #2251 retro backtest stat trhov (esá / dvojchyby)

- Zmena: `research/retro_2251_stat_markets.py` (read-only), riadky `source=retro` v `reports/top_n_curve.csv` a `reports/calibration_deciles.csv`; existujúce riadky označené `source=live_2251`.
- Dáta: tbt-data release tbt-data-v1 `history-2025.parquet`, `history-2026.parquet`; `tbt-data/research/propline-evening-odds` (2026-11-17 – 2026-12-15). Žiadne API volania, žiadny zápis do CDB.
- Test evidence: `PYTHONPATH=api python3 research/retro_2251_stat_markets.py --history … --propline … --out-dir reports` → line_records 3647, candidates 2250, late_lines_skipped 1126, unmatched 238, missing_stats 28; holdout od 2026-12-02 (14 dní).
- Výsledok (holdout, top 10/deň, esá): hit 62,3 % (CI 56,2–68,5, bootstrap po dňoch, pick-weighted), avg kurz 1,169 → trh implikuje 86,9 %; ROI −29,5 %. Dvojchyby: 1 deň v holdoute, nehodnotiteľné.
- Obmedzenia: hranice gemov/setov v archíve PropLine nie sú (len h2h od 12.12.) → nevyhodnotené; víťazní kandidáti z #2251 sú len agregované, preto spoločný rebríček víťaz+stat nie je možný; P(over) je normálna aproximácia nad produkčnou projekciou (produkcia počíta superioritu, nie hranicu).
- Riziko: žiadne (výskum). Rollback: revert commitu.
- Review fix: kurzy poolované len z pozorovaní ≤ cutoff; kľúč podľa celého mena, zápasy s rovnakým priezviskom oboch hráčov a nejednoznačné párovanie zahodené; milestone sa parsuje z názvu outcome bez ohľadu na line_type (+ Over s point); bootstrap sum(hits)/sum(picks). Fixture z tests/test_propline_evening_odds.py: 2 milestone záznamy (Zverev 10+, 11+) + 1 Over (Shelton 10.5).
- Len zápasy so statusom finished/completed sa vyhodnocujú (retired/interrupted → vynechané); výsledky nezmenené (CDB snapshot obsahuje len finished).
