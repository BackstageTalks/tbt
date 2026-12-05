# 2026-12-04 – ITF import: identita cez presnú zhodu ID hráčov (C-031, #2065)

**Zmena:** `verified_event` (scripts/itf_staging_auto.py) prijme udalosť aj vtedy, keď sa líši text názvu turnaja alebo zápis mena, ale **ID oboch hráčov sa presne zhodujú** s CDB. Strana zápasu sa vtedy určí podľa ID. Ostatné kontroly sú bez zmeny: ITF úroveň, ukončený zápas s víťazom, štart v kanonickom týždni, zhodný víťaz, jedinečné ID udalosti, NULL-only a konflikty; `proof()` naďalej vyžaduje priamu zhodu ID. Bez zhody ID platí pôvodné prísne porovnanie textu. Nikdy nie samotné priezvisko.
**Dôkaz:** nová dávka `itf-auto-2022-03-08-2023-03-06` (2 669 riadkov, SHA zhodné s release), CDB `dd6e7b43`, produkčná `prepare_rows()`: main 0 riadkov na import → tento PR **1 348 riadkov / 21 312 hodnôt** (50,5 %). Príklady rozdielov textu: „M25 Rovinj“ vs. „Croatia F2, Singles“, „M15 Monastir“ vs. „Tunisia F14, Singles“. Zvyšných 1 286 riadkov má iné ID hráčov → vyžaduje crosswalk (samostatne).
**Testy:** 3 nové (`test_exact_player_ids_tolerate_tournament_and_name_text`, `test_exact_ids_still_require_winner_week_level_and_finished`, `test_without_exact_ids_text_must_match_exactly`); ITF + writer-lock testy 69 passed.
**Riziko:** zápis do CDB sa nespúšťa; import ostáva za `BLINQ_ITF_AUTO_IMPORT` a chráneným zápisom (zámok, prewrite, readback). Najprv dry-run.
**Rollback:** revert tohto PR.
