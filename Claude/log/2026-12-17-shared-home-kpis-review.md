# Spoločné KPI: oprava troch nálezov z kontroly #2432 (#2422)

- **1. Pamäť drží len štyri hodnoty.** Odstránené držanie zoznamov výsledkov a rozpoznávanie podľa identity. Vydané riadky sa odtláčajú z aktuálneho obsahu pri každej požiadavke, bez profilových polí hráčov, ktoré KPI nečítajú (test zaznamenáva čítané polia). Regresia: zmena vnoreného výsledku v tom istom zozname sa prejaví hneď. Ďalší test overuje, že zoznam sa po požiadavke uvoľní.
- **2. TODAY cez skutočný render.** Skutočný handler aj `app.js` v Chromiu, 390 a 1440 px, 5 členstiev, 8 variantov ponuky (neznámy povrch, kurz vnorený aj ako text, jediný tip, tip aj vo VALUE, žiadny tip): karty člena a Admina zhodné. Test beží v kontrole prehliadača na CI a preskočenie sa počíta ako chyba.
- **3. Vypnutá cesta nič nepočíta.** Odtlačok archívu sa počíta až na vyžiadanie. Test zlyhá, ak sa pri vypnutom prepínači spustí akýkoľvek odtlačok.
- **Meranie proti `main` pred #2432 (2577c5f), lokálne, syntetických 1 000 vydaných a 1 500 archívnych riadkov, procesorový čas na požiadavku p50/p95 ms:** pôvodný main 40,8/69,4; oprava vypnutá 42,0/72,4; zapnutá 41,6/69,9. Samotný odtlačok 2,3/3,3. Pri 8 súbežných klientoch na 2 jadrách boli časy zašumené: pôvodný main 383/523, vypnutá 420/575, zapnutá 490/679.
- **Mobil, iba lokálne (390 px, CPU 4× spomalené, od požiadavky po vykreslenie KPI) p50/p95 ms:** pôvodný main 92/152, vypnutá 96/143, zapnutá 105/170.
- **Chýba:** staging, reálne účty, skutočný telefón a produkčné časy. Repo staging pre web nemá.
- **Riziko:** nízke, prepínač ostáva vypnutý. Vzorce ani oprávnenia sa nemenia. **Návrat:** revert tohto PR; pri zapnutom prepínači ho najprv vypnúť.
