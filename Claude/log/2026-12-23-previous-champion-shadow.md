# Tieň: predchádzajúci produkčný model vedľa nového

- **Prečo:** po nasadení 7.2.3 bol rovnaký model v produkcii aj v tieni, takže nebolo s čím porovnávať. Vlastník schválil 23. 12. 2026 tieň pre 7.2.1.
- **Zmena:** aktivácia tieňa púšťala iba model hodnotený proti súčasnej produkcii. Nový champion nahradil 7.2.1, preto to jeho správa nikdy nemôže spĺňať. Teraz prejde aj model, ktorý podľa posledného záznamu o nasadení súčasný champion nahradil: musí sedieť SHA-256 a verzia oboch modelov aj označenie zálohy a záloha musí existovať.
- **Bez zmeny:** starší alebo iný model neprejde. Produkcia sa nemení, automatické povýšenie ostáva vypnuté, uložené porovnania sa neprepisujú.
- **Testy:** `tests/test_activate_shadow_candidate.py` vrátane odmietnutia pri nesúlade každého poľa, pri staršom zázname a bez zálohy.
- **Riziko:** nízke, zápis iba do tieňa s návratom pri chybe. **Návrat:** revert PR; do tieňa sa dá vrátiť 7.2.3 tým istým workflow.
