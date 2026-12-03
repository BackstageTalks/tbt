# C-011: cesta potvrdenia pre generáciu pred 06:00 (prepared_offer_day)

**Zmena (#1979, nadväzuje na #2028):** generácia 05:44 pre deň D sa potvrdzuje o 05:5x, keď je reálny stávkový deň ešte D-1. Doteraz by pri zapnutom `TBT_MORNING_EARLY_PUBLICATION`:
- `pipeline.py` carry-forward s reálnym časom (D-1) zahodil všetky D riadky z feedu a `prepared_offer_day` sa dostal iba do návratovej hodnoty, nie do nahraného `feed.json` → o 06:00 prázdna a `stale` ponuka;
- snapshot (`build_confirmed_daily_offer_snapshot`) vznikol pre D-1 bez D riadkov a bez `prepared_offer_day` → Telegram pre D zablokovaný (`Final offer unavailable` / `Wrong betting day`);
- Telegram fence (`verify_frozen_daily_offer`) porovnával D ponuku s včerajšou odoslanou rezerváciou D-1 → zlyhanie;
- issued authority sa zapísala pod D-1, server (`/internal/issued-offer-authority`) by D manifest odmietol → člen o 06:00 bez autorizovaných kariet.

Oprava: `prepared_offer_clock` (publication.py) = 06:00 dňa D iba pre striktne platný `prepared_offer_day` a reálny čas ešte v D-1, inak presne `now`. Použité len na priradenie dňa (snapshot, fence, authority, server validácia); `issued_at`/`generated_at` ostávajú reálne. `carry_forward_prepared_offer`: D sekcie na hodinách D, z D-1 iba už vydané riadky (člen vidí D-1 do 05:59:59, D od 06:00:00, `stale=false`). Snapshot nesie `prepared_offer_day`. Poistka `assert_no_prepared_offer_regression` (iba pri zapnutom prepínači) nedovolí D-1 generácii prepísať už pripravený D snapshot (pipeline pred uploadom, confirm pred uploadom). `data.yml` mapuje `vars.TBT_MORNING_EARLY_PUBLICATION` (iba presne `true`, inak `false`) – samotná premenná sa nemení.

**Testy:** `tests/test_c011_confirm_path.py` (CET 2. 12., CEST 2. 7. 2027, 28. 3. a 31. 10. 2027): hodiny, D-1 do 05:59:59 / D od 06:00:00, snapshot D, Telegram iba od 06:20, fence, authority (klient aj server), regresná poistka, watchdog, flag OFF bez zmeny. Súvisiace sady (c011, r55, Telegram fence/publisher, issued authority, morning*, deploy-current, reconcile, release store) zelené; celé `tests/` lokálne bez zlyhaní mimo chýbajúcich `pyarrow`/`google.api_core`.

**Riziko:** D snapshot nahradí D-1 snapshot o 05:5x namiesto 06:0x (D-1 riadky ostávajú v ledgeri, feede a D-1 authority). Prepínač ostáva vypnutý.

**Rollback:** revert PR; pri vypnutom prepínači feed bez `prepared_offer_day` → `prepared_offer_clock` vracia `now`, správanie nezmenené.

## Oprava podľa Codex review #2035 (2026-12-03)

- **Prepínač vo všetkých job-och:** `TBT_MORNING_EARLY_PUBLICATION` (iba presne `true`) je teraz aj v `deploy` job-e `data.yml` (spúšťa `prepare_feed`, readback a `confirm`), v `deploy` job-e `player-enrichment.yml` a v `ui-hotfix-deploy.yml`. Regresná poistka v confirm sa tak pri zapnutom prepínači naozaj aktivuje. Premenná sa nemení.
- **Readback cieľového dňa:** `verify_live_serving_readback.py --require-target-day` (v `data.yml` iba pri zapnutom prepínači): feed s `prepared_offer_day` musí byť striktne platný pre presne ten deň voči reálnemu času; feed bez neho musí byť generovaný v obsluhovanom stávkovom dni. Aktuálnosť starého dňa pred 06:00 už nestačí.
- **Prísny deň D:** `prepared_offer_fresh(..., now=)` vyžaduje, aby D bol aktuálny alebo bezprostredne nasledujúci stávkový deň voči reálnemu `now` a generácia nebola v budúcnosti; `prepared_offer_clock` navyše vyžaduje reálny deň presne D-1. D+2, D-2, budúca generácia a hranice 05:00/06:00 testované. Rovnaké pravidlo vo `visible_feed` aj Telegram `select_groups`.
- **OFF s markerom:** confirm a `prepare_feed` používajú prepared clock iba pri zapnutom prepínači; inak presne `now`.
- **Start-check pred zobrazením:** pri `--check-offer-starts` confirm spustí `emit_offer_start_check` na lokálnom snapshote ešte pred uploadom ledgeru/snapshotu a pred sync autority (pôvodná kontrola po readbacku ostáva).
- **Priamy test `_publish_predictions`:** zmrazený čas 05:44 (CET aj CEST), ON → feed `prepared_offer_day=D`, snapshot D, reálny `generated_at`; OFF → bez markera, snapshot D-1, bajtovo zhodné s neprítomným prepínačom.

**Testy:** `tests/test_c011_confirm_path.py` 51 passed; súvisiace sady (r55, Telegram, issued authority, morning*, deploy-current, dry morning, feed freshness, offer start check, serving readback, workflow kontrakty) 445 passed. Nie je to živý beh; prepínač ostáva vypnutý.
Recovery checks start times of new TOP, VALUE and ace rows immediately before upload. Exact already-issued rows remain eligible for recovery. Confirmation rejects incomplete issuance evidence, including ordinary deploy-current. Windows focused suites: 66 passed; POSIX-only file mode assertion fails on NTFS.

## Oprava review blokerov B1/B2 (2026-12-03)

- **B1 (OFF = main):** `emit_offer_start_check` pri `INCOMPLETE` (preplánovaný zápas, chýbajúci `issued_at`) iba zaloguje alert a confirm pokračuje; výnimku hodí iba pri zapnutom `TBT_MORNING_EARLY_PUBLICATION`. `VIOLATION` sa nemení (vždy alert + výnimka).
- **B2 (OFF = main):** `morning_recovery.py fresh` (teraz funkcia `fresh`) spúšťa `verify_new_offer_starts` iba pri zapnutom prepínači; rozšírenie `fresh` kroku o `[deploy-current]` commit a `--check-offer-starts` o deploy-current v `data.yml` je tiež podmienené prepínačom. Pri OFF je správanie zhodné s main.
- **ON:** nové (nevydané) karty, ktoré už začali alebo majú neplatný/chýbajúci štart, sa pred uploadom vyradia z `feed.json` s alertom; presne vydané riadky ostávajú. Ak by vyradenie vyprázdnilo celú ponuku (alebo chýba sekcia), nevyradí sa nič a feed sa publikuje ako na main s alertom – nikdy prázdny deň. Pozn.: prepis `api/data/feed.json` nastáva až po príprave feedu; prepínač ostáva vypnutý.

**Testy:** `tests/test_offer_start_check.py` – OFF regresie (preplánovaný zápas / bez `issued_at` → confirm pokračuje; začatá nová karta pri recovery → feed bajtovo nezmenený), ON (fail-closed INCOMPLETE, vyradenie začatej karty, vydaný riadok ostáva, prázdny/čiastočný/chýbajúci ledger → nikdy prázdny deň), VIOLATION pri oboch stavoch. Sady c011/offer_start/morning*/confirm/publication/telegram/deploy/comparator: 6723 passed, 3 failed (`test_preproduction_r61`, chýba `google.api_core` v prostredí).
