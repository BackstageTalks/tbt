# 2026-12-04 – Výsledky v ledgeri: historický príjem v rozsahu ponuky (#2071)

**Zmena:** `RapidTennisClient.matches_for_day` (api/tbt/providers/rapidapi.py) používa pre historický príjem rovnaký rozsah ako pre ponuku (`is_match_winner_offer_scope`: ATP/WTA, Challenger, WTA 125, Davis/BJK Cup). #1755 (53bae5d5, 22. 11.) nechal historický príjem len na 250+, kým ponuka od #1753 vydáva aj Challenger/WTA 125. Dokončené zápasy týchto tipov sa preto nestiahli a `reconcile_ledger()` nemal čím vyhodnotiť → od 22. 11. 0 vyhodnotených tipov v ledgeri (Codex C-035, #2071 komentár 7412757335; Claude: ledger 830594818, 31–38/deň do 20. 11., potom 0). ITF ostáva zatvorené (samostatná politika).
**Testy:** `test_historical_scope_matches_offer_scope_so_issued_picks_settle` (nahrádza test 250+), `test_daily_provider_opens_offer_tiers_but_not_itf`; testy rozsahu a príjmu 168 passed.
**Riziko:** viac API požiadaviek pri historickom príjme (Challenger, WTA 125); v rámci existujúcich limitov, vlastník potvrdil prioritu dát pred šetrením kvóty. Výber, kurzy, KPI ani vydané tipy sa nemenia; výsledky dopĺňa existujúci `reconcile_ledger()`.
**Overenie po nasadení:** ďalší denný beh musí vyhodnotiť tipy od 22. 11.; ak lookback nepokryje celé obdobie, jednorazový beh so `--start 2026-11-22`.
**Rollback:** revert tohto PR.

**Doplnok (Codex review P1, dc693e17):** Davis/BJK Cup sa z historického príjmu vynechávajú. Kontroly jednotlivcov a zápasov krajín bežia len pre ponuku, takže by do CDB mohli preniknúť ID krajín. Challenger a WTA 125 ostávajú. Testy 180 passed.
