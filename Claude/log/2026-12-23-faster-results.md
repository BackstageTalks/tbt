# Rýchlejšie výsledky a načítanie webu

- **Prečo:** vlastník 23. 12. 2026: výsledky sa načítavajú dlho a pri voľbe 3 dní netreba sťahovať 30.
- **Výsledky:** stiahne sa iba zvolené obdobie (1 až 30 herných dní, 06:00 až 06:00). Dlhšie obdobie sa dotiahne, až keď ho člen vyberie. Filtre ostávajú dostupné aj počas načítania.
- **Menej práce servera:** každá stránka výsledkov prepočíta celý prehľad člena, preto má stránka 30 dní a celej histórie 2 000 riadkov namiesto 500. Prístupové práva, vylúčenia a kontrola zmeny počas sťahovania sú bez zmeny.
- **Obrázky:** `/assets/*` sa v prehliadači držia hodinu (predtým 30 sekúnd), ďalší deň sa ukáže uložený a nový sa stiahne na pozadí. Vymenený obrázok s rovnakým názvom preto člen uvidí najneskôr pri ďalšom načítaní po hodine. Pozadie stránky má 149 kB namiesto 281 kB.
- **Nemerané:** čas načítania výsledkov prihláseného člena v produkcii.
- **Bez zmeny:** ROI, KPI, model, výber tipov. Návrat: revert PR.
