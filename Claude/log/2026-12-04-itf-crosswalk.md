# 2026-12-04 – ITF import: crosswalk ID hráčov z dôkazov + čiastočné potvrdenie dávky (C-031 A3, #2065)

**Zmena (scripts/itf_staging_auto.py):**
- `build_crosswalk(rows)`: Tennis API ID → kanonické ID iba z dôkazov v staging riadkoch (presné plné mená oboch hráčov, ITF úroveň, ukončený zápas v kanonickom týždni, víťaz zhodný s orientáciou podľa mien). Pár sa prijme pri ≥ 2 nezávislých udalostiach, jednoznačne v oboch smeroch a ak provider ID nie je zároveň kanonickým ID. Nejednoznačné ostanú nevyriešené. Nikde sa neukladá, vždy sa vytvorí znovu z dát.
- `verified_event`/`proof`: crosswalk sa použije iba pri presných plných menách a keď sa obaja hráči namapujú na hráčov kanonického zápasu. Ostatné kontroly (víťaz, týždeň, úroveň, jedinečnosť udalosti, NULL-only) bez zmeny.
- Receipt `VERIFIED_PARTIAL` s počtom `unresolved_rows`: dávka je vybavená po overenom importe všetkých preukázateľných riadkov, inak by 48h brána zablokovala zber natrvalo. Nič sa nemaže; `--all` môže zvyšok doimportovať neskôr.
**Dôkaz:** dávka `itf-auto-2022-03-08-2023-03-06` (2 669 riadkov), CDB `dd6e7b43`, produkčná `prepare_rows()`: ráno 0 → #2075 1 348 → **s crosswalkom 2 279 riadkov / 36 021 hodnôt (85 %)**, crosswalk 210 párov, nevyriešených 355.
**Testy:** 4 nové (crosswalk ≥ 2 udalosti a bijekcia, odmietnutie mena/víťaza/úrovne, použitie len s presnými menami, čiastočný receipt); ITF + writer-lock 73 passed; celá sada 6968 passed, 3 failed (Firestore, padajú rovnako na main).
**Riziko:** zápis do CDB len cez existujúci chránený import (zámok, prewrite, readback, nulový druhý beh) a až po zapnutí `BLINQ_ITF_AUTO_IMPORT` vlastníkom. Najprv dry-run.
**Rollback:** revert tohto PR.

**Doplnok (Codex review #2078):** P1: dôkaz pre crosswalk sa započíta iba ak zápas existuje v aktuálnom CDB, staged identita sa presne zhoduje s `canonical_identity` a provider udalosť patrí jedinému zápasu (rovnaké pravidlá ako import). P2: potvrdené dávky v novom formáte sa načítajú ako dôkaz len na čítanie, takže mapovanie po receipte nezmizne; importujú sa naďalej len nepotvrdené dávky. Reálna dávka: 210 párov, 2 279 riadkov (bez zmeny). Nový test P1; ITF testy passed.
