# Turnajový pavúk: predikcie a meranie úspešnosti

**Stav pri príprave PR: PREPARED.** Vlastník výslovne schválil dokončenie a aplikovanie vrátane PR, push a nasadenia. Offline implementácia je overená; browser a produkčný dôkaz musí potvrdiť nový CI/deploy run. Nevytvára sa model, nemení sa CDB ani provider rozpočet. Náhľad obsahuje označené ilustračné údaje; jeho 75 % nie je výsledok BlinQ.

## Východisko a rozsah

- Overený GitHub `main`: `b813d96ae396f4c140abcf688d6e7fbc3a88e609`.
- Vetva `feat/bracket-predictions-20261129` vychádza z uvedeného main. Predchádzajúce nesúvisiace lokálne opravy autentifikácie sa nepribaľujú.
- Presný patch bol bez konfliktov aplikovaný na čistý checkout uvedeného main; na tejto integrácii prešlo 155 Python testov a 18 Node testov. Zdedené rozdiely CRLF v nesúvisiacich súboroch sa do patchu nezahŕňajú.
- Zmenené sú frontendové súbory pavúka a cache parametre v `web/index.html`, backend `bracket.py`, nový collector `bracket_observations.py`, integračná vetva existujúceho status workera, cielené testy a tento záznam.

## Čo uvidí používateľ

Pri zápase sa zobrazuje **BlinQ tip, meno tipovaného hráča, pôvodná pravdepodobnosť a stav**: správny, nesprávny, čaká na výsledok, čaká na overenie alebo nezapočítaný. Zápas bez uloženého tipu má zrozumiteľný stav Bez predikcie. Zvýraznenie skutočného víťaza zostáva nezávislé od modelového tipu.

Nad pavúkom je úspešnosť celej edície turnaja, počet správnych a nesprávnych tipov, čakajúce a nezapočítané tipy a počet aktuálnych zápasov bez predikcie. Detail uchováva pôvodné percento, samostatný čas uzamknutia a prvého trvalého uloženia, verziu modelu a zdroj. Tlačidlo Podľa kôl otvorí podrobnejšie štatistiky. Aktuálna analýza zápasu pôvodný tip neprepisuje.

Na následné zadanie vlastníka sú povrchy tmavšie a používajú spoločné farebné premenné stránky Výsledky; pozadie zostáva priesvitné. Navigácia kôl podporuje kliknutie, šípky, Home a End; komponent zachová pozíciu po obnovení feedu. Spojnice používajú explicitné postupové väzby a merané rozmery kariet. Pri čiastočnom žrebe sa neznáme väzby nevymýšľajú. Mobilné pravidlá sú implementované, ale vizuálne overenie prehliadačom zostáva otvorené.

## Definícia úspešnosti

```text
úspešnosť = správne / (správne + nesprávne)
```

Do menovateľa sa dostanú iba overené výsledky pôvodných predzápasových predikcií. Pending, skreč, void, zmena hráčov a rozporné či neplatné dôkazy sú vedené samostatne. Pri nulovej vyhodnotenej vzorke sa zobrazí pomlčka; skutočných 0 úspechov z nenulovej vzorky sa zobrazí ako 0 %. Každý typovaný súhrn overuje konzistenciu počtov. Ide o samostatné meranie pavúka, nie prepis hlavného produkčného KPI ani výpočet yieldu.

## Zaznamenávanie a vyhodnocovanie

1. Existujúci status worker použije overený budúci zápas s presnou identitou eventu, edície a oboch hráčov. Prednosť má úplný vydaný Match Winner tip; inak sa použije existujúci zmrazený modelový artefakt. Nevykonáva sa tréning ani aktivácia nového modelu.
2. Nový v2 kontrakt uchováva hráča, pravdepodobnosť, model, zdroj, kvalitu, čas generovania, čas zmrazenia rozhodnutia a plánovaný začiatok. Budúce časy artefaktu či neplatné pravdepodobnosti sa odmietajú. Existujúci kontrakt sa pri ďalšom behu neregeneruje. Pri vydanom tipe bez samostatného času generovania je `issued_at` poctivo označený ako horná hranica času vzniku, nie presný čas inferencie.
3. Správnosť sa potvrdí výsledkom a dôkazom predzápasovosti: buď explicitným skutočným začiatkom po prvom trvalom uložení, alebo neskorším čerstvým pozorovaním `notstarted`. Alternatíva vyžaduje `frozen_at <= first_persisted_at < capture_started_at <= observed_at < scheduled_at`, zhodnú identitu a nemodifikovaný provider payload. Cache ani čas opätovného čítania starého snapshotu tento dôkaz nevytvárajú. Skutočný začiatok má prednosť.
4. Bez časového dôkazu zostáva aj známy výsledok v stave Čaká na overenie. Starým záznamom sa nevytvára dôkaz v2 a odohrané zápasy nedostávajú spätne vymyslené tipy. Opakovaný zhodný výsledok nemení ani čas vyhodnotenia. Rozporný neskorší víťaz vedie k vylúčeniu a zachovaniu pôvodného výsledkového dôkazu.
5. `prediction_history` zachováva záznamy aj po odstránení turnaja zo sedemdňového prezentačného prehľadu. Súhrn počíta celú edíciu, nie iba práve viditeľné kolo. Viac zobrazení rovnakého zápasu nevytvára viac výsledkov.

### Opravy finálneho logického auditu

Po jednom dohranom semifinále je finále správne reprezentované ako jeden známy finalista a TBD; chýbajúce ID už nespôsobí pád. Obe postupové väzby zostávajú správne a syntetický slot nedostáva fiktívny event ani tip.

`frozen_at` je čas uzamknutia rozhodnutia v pamäti. `first_persisted_at` má nezávislý Azure readback dôkaz (`Last-Modified + 1 sekunda`, konzervatívny horný okraj časovej presnosti; pôvodný čas a ETag zostávajú uložené). Neskoršie čítanie ani CAS tento prvý doklad neposunú. V2 výsledok vyžaduje `generated_at <= frozen_at <= first_persisted_at < actual_started_at`, alebo vyššie uvedené čerstvé pozorovanie. Bez receipt je stav Čaká na overenie; neskoré uloženie je vylúčené. Ak pred samotným uploadom uplynie začiatok nového comparator zápasu, taký nový tip sa nezverejní. Hranicu počas uploadu zachytí následný serverový receipt. Žiadna výnimka pre offer nemení hlavné TOP/VALUE KPI.

## Autonómny beh a úložisko

Príprava predikcií sa presunula pred pomalšie Azure zápisy a čítania. Existujúce limity zostali: maximálne 4 comparator pokusy, lokálne okno pod 2 sekundy a guard inferencie pod 17 sekúnd od začiatku workera. Nový perzistentný cursor strieda kandidátov; nedostupné prvé štyri dvojice už trvalo neblokujú ostatné. Všetky platné vydané tipy sa spracujú pred obmedzenou fallback inferenciou. Po overení uložených statusov prebehne už iba zosúladenie výsledkov, bez druhej inferencie.

Zápis zostáva chránený pôvodným ETag/CAS mechanizmom. Úspech vyžaduje nezávislé presné načítanie uloženého snapshotu. Worker vracia `brackets.status`, `brackets.readback_verified`, `brackets.recorded`, `brackets.editions`, `brackets.inference_attempts` a `brackets_readback_verified`. Pri chybe je uvedená fáza a trieda chyby. Samotné HTTP 200 hlavného status workera nepotvrdzuje úspech pavúka; zachováva sa nezávislé spracovanie hlavného výsledkového archívu a následných existujúcich krokov.

Provider limity, scheduler ani CDB sa nemenia. Nejde o záruku predikcie pre každý zápas: treba overené identity, kontext a dostupný model; dlhý provider scan môže naďalej spotrebovať existujúci časový rozpočet. Po nasadení treba sledovať reálny počet uložených tipov, nie len dostupnosť endpointu.

Prístupové pravidlá zostali zachované. Bez oprávnenia na analýzu backend nevracia uložené predikcie a štatistiky. Frontend ich skryje aj v neaktuálnom payloade a pri odobratí práva zatvorí otvorený detail s predikciou.

## Vykonané overenie

- **155 Python testov prešlo:** v2 kontrakt, časové a identitné hranice, vydané tipy, história, výsledky, alternatívny dôkaz predzápasovosti, rotácia, oprávnenia, CAS/readback, reálny worker s mockovanými hranicami a existujúce status/schedule regresie.
- **18 Node testov prešlo:** geometria a lifecycle spojníc, nemenný tip, neplatné údaje, správny menovateľ, prázdna vzorka, dôvody stavov a SK/CS/EN.
- Kontrola syntaxe Python a JS a `git diff --check` pre odovzdávané súbory.
- Testy nevyužívajú produkčné dáta; regresný Python runner má explicitne zakázanú socket konektivitu. Simulovaný pomalý archív neposúva skutočné hodiny ani nečaká.

Presné súbory Python regresie:

```bash
python3 -m pytest -q \
  tests/test_bracket_prediction_worker_contract.py \
  tests/test_bracket_prediction_tracking.py \
  tests/test_bracket_tournament_stats.py \
  tests/test_bracket_feed.py \
  tests/test_bracket_analysis_access_20261127.py \
  tests/test_schedule_worker_readback_contract.py \
  tests/test_match_status_runtime.py \
  tests/test_verify_bracket_deployment.py
node --check web/bracket.js
node --test tests/test_bracket_geometry.cjs tests/test_bracket_predictions_ui.cjs
```

## Produkčné overenie v CI

Do existujúceho Test and deploy workflow patria Node testy, 17 browser scenárov pavúka a pôvodné browser testy turnajových štatistík. Screenshoty a výsledok s hashmi komponentu sa ukladajú ako PR artifact. Nasadenie používa pôvodné povinné kontroly a ochranu aktuálneho main.

`verify_bracket_deployment.py` po nasadení porovná presný Git SHA deploymentu a SHA-256 oboch živých bracket assetov s nasadzovanými súbormi. Následne číta nový tokenom chránený GET `/v1/internal/bracket-readback`, ktorý potvrdí backendovú implementáciu a vráti iba overené agregované počty. Endpoint nespúšťa inferenciu, provider, CDB ani zápis. Chyba úložiska nie je úspešná prázdna odpoveď. Žiadny ručný match-status dispatch nie je súčasťou tohto readbacku.

## Otvorená browser a produkčná kontrola pri príprave PR

Pripravených je **17 offline browser scenárov** vrátane šírok 320, 390 a 1440 px, produkčných CSS, kariet, súhrnu, dialógov, obnovenia, zamietnutia a odobratia práv a oneskorených odpovedí. Neboli vykonané: miestny Chromium wrapper odkazuje na chýbajúcu binárku, štandardné stiahnutie vrátilo HTTP 403 a cloudový prehliadač nemá prístup k lokálnemu serveru. Tieto scenáre nie sú vykázané ako úspešné.

Po sprístupnení prehliadača:

```bash
BLINQ_BROWSER=/absolutna/cesta/chromium python3 tests/browser_bracket_finish.py --out /tmp/blinq-bracket-qa
```

Pred nasadením vykonať túto sadu a existujúce `tests/test_browser_bracket_tournament_stats.py`; následne skontrolovať snímky. Pred integráciou znovu overiť main a súbežné zmeny. Po schválenom nasadení overiť publikované assety a API, prvý skutočný uložený záznam s pôvodnými časmi a `brackets_readback_verified=true`; potom prvý výsledok a jeho zahrnutie do správneho menovateľa. **Produkčné zaznamenávanie ani úspešnosť touto lokálnou zmenou zatiaľ nezačali.**
