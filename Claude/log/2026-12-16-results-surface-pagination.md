# #2273 — Lokalizácia povrchov a šípok vo Výsledkoch

- **Zmena:** Prekladá iba zobrazované názvy známych povrchov. Filter ďalej
  používa pôvodné hodnoty, vrátane zaradenia `indoor_hard` pod `hard`.
  Obe šípky dostávajú prístupný názov pre SK/CZ/EN; nemení sa vzhľad,
  rozsah, výpočet výsledkov, prístupové práva ani rozloženie stránky.
- **Pred/po:** Chromium, syntetická zostava 54 výsledkov, SK 390/1440 CSS px,
  EN a CZ 1440 CSS px. Rovnaké hodnoty filtra v oboch verziách. Antuka:
  50 → 1 → 50 cez Enter a medzerník; tvrdý povrch: 2 vrátane haly.
  Predtým SK `clay`/`hard` a šípky bez textových názvov, potom
  `Antuka`/`Tvrdý povrch` a lokalizované prístupné názvy.
- **Fokus:** Po aktivácii ostáva na rovnakej šípke, kým je dostupná. Na okraji
  prejde na opačnú šípku. Pri ovládaní klávesnicou ostáva ovládací prvok viditeľný.
  Obnova fokusu sa vykonáva iba pri aktivácii šípky. Snímky pred/po pri 390 a 1440 px
  používajú pôvodných 54 výsledkov. Samostatný scenár so 108 riadkami skúša strednú stranu.
- **Overenie:** Cielené pytest (48 testov), kontrola syntaxe a runtime
  kontrakt Node, browser test `tests/browser_results_surface_pager.py` v CI.
- **Riziko:** Nízke; nerobí sa zmena dát ani volanie externých poskytovateľov.
  Neznáme povrchy ostávajú zobraziteľné pôvodným čitateľným spôsobom.
- **Návrat:** Revert tohto PR obnoví predošlé názvy a odstráni nový test.
