# Oprava vyhodnotenia, súbežných zápisov, kontroly účtov a prekladov (22. 12. 2026)

## Vyhodnotenie: skreč po rozhodnutej čiare es a chýbajúci počet súpera

- **Skreč:** živé vyhodnotenie (`match_status`), web aj Telegram uznávajú výsledok es O/U, ak hráč čiaru prekročil ešte pred skrečou. `reconcile_ledger` ten istý tip označil VOID, takže súhrnné ROI v pipeline sa líšilo od Výsledkov. Teraz platí to isté pravidlo: iba výslovná skreč, `player_total_ou` a overený počet nad čiarou. Walkover, neúplné skóre, chýbajúce štatistiky a ostatné trhy ostávajú VOID.
- **Chýbajúci počet súpera:** do výsledku sa uložilo `NaN`. Pipeline ho zmenila na `null`, preto každý ďalší beh videl rozdiel a zapísal nové `corrected_at`, hoci sa nič neopravilo. Teraz sa ukladá `null`.
- **Dôkaz:** `tests/test_projection_settlement_consistency.py`; tri prípady bez opravy padajú.
- **Riziko:** najbližší beh prepočíta aj staršie tipy, ktoré ešte majú zápas so štatistikami v histórii. Pri skrečiach nad čiarou sa VOID zmení na výhru alebo prehru a posunie sa ROI es. Vydané tipy, kurzy a čiary sa nemenia. Na produkcii neoverené.
- **Návrat:** revert PR.

## Súbežný zápis: nestratiť zaplatené kurzy a nečítať CDB uprostred publikovania

- **PropLine kurzy:** beh 50987005449 (22. 12. 2026, 06:06 UTC) skončil na `GitHub persistence HTTP 409`. Iný zápis posunul vetvu `tbt-data`, už stiahnuté kurzy sa neuložili. 409 sa teraz opakuje v rovnakom limite 4 pokusov, ako to už robí `odds_snapshot.py`. Telo je rovnaké, novší súbor sa neprepíše.
- **Pripravenosť modelu:** beh 51133487095 čítal CDB počas jej zápisu a spadol na `checksum mismatch for history-2022.parquet`. Teraz počká 90 s a celý balík overí znova, najviac trikrát. Trvalý nesúlad aj ostatné chyby ďalej končia červeným behom.
- **Dôkaz:** `tests/test_concurrent_writer_retries.py`, offline. Bez volania poskytovateľov, bez zápisu do CDB. Na produkcii neoverené.
- **Riziko:** kontrola pripravenosti môže trvať o 3 minúty dlhšie. **Návrat:** revert PR.

## Kontrola účtov a preklady členstva (22. 12. 2026)

- Denná kontrola neaktivity: chyba pri jednom účte už nezastaví ostatné. Ak sa prístup medzitým zmení, zápis EXPIRED ho neprepíše.
- DE/PL/HU: texty s `{plan}` sa prekladajú pred dosadením názvu členstva. Predtým sa preklad nenašiel a ostala angličtina. V DE/HU sú opravené preložené zástupné znaky.
- Overené lokálne testami, nenasadené.
