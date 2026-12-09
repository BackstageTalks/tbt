# 2026-12-09 SETY/GEMY: sila súpera + value filter

Príčina +2,3 gemu: projekcia ignorovala rozdiel síl hráčov. Backtest 47 133 Bo3 zápasov
(2026-03..11, no-vig kurzy z bulk-odds): skutočnosť − projekcia
| |p−0,5| | 0–0,1 | 0,1–0,2 | 0,2–0,3 | 0,3–0,4 | 0,4–0,5 |
| gemy | +1,22 | +0,84 | +0,25 | −1,05 | −3,12 |
| 3 sety (pred → skut.) | 0,29→0,36 | 0,29→0,33 | 0,28→0,29 | 0,26→0,20 | 0,23→0,09 |

Zmena:
- `_matchup_adjust` (Bo3): baseline + c + k·(raw−baseline) + a·m + b·m² + atp; m = |p1−0,5| z predikcie.
  Koeficienty GAMES_MISMATCH / LONG_MISMATCH v sg_selection.py. Bo5 bez zmeny.
- OOS (posledných 30 %): MAE gemov 4,524 → 4,431; Brier 3 sety 0,2004 → 0,1966.
- Value gate v pipeline: publikovať SETY/GEMY len ak projection_confidence × kurz > 1 (report `sg_value_gate_dropped`). Shadow bez zmeny.

Testy: tests/test_sg_selection.py 11 passed (aj Bo3 Under konzistencia projekcie) (nový test_matchup_adjust_*; ostatné s identitou koeficientov);
`pytest -k "sg or sets or games or pipeline or projection"` 247 passed (22 collection errors = chýbajúce lokálne závislosti, bez súvisu).
Riziko: menej SETY/GEMY v ponuke (value gate + konzervatívnejšie projekcie). TOP/VALUE/ESÁ/LOCKS/champion bez zmeny.
Návrat: revert PR.
