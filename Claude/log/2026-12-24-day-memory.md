# Denné prepočty: menej pamäte na históriu

**Prečo:** denný prepočet 24. 12. o 8:15 dosiahol 14,2 z 16 GB, samotná história 996 749 zápasov zabrala 12,0 GB. Nočné dopĺňanie pridáva asi 10 000 zápasov, teda asi 120 MB za noc.

**Zmena:** denný prepočet (`current-refresh`) načíta históriu so zdieľanými textami, rovnako ako ranný beh od 23. 12. Ten s tou istou históriou v rovnaký deň potreboval 9,7 GB. Tréning a spätné testy sa nemenia.

**Predikcie sa nemenia:** záznamy sú totožné, ponuka je bajt po bajte rovnaká (`tests/test_history_offer_equivalence.py`).

**Overiť po nasadení:** riadok `memory_checkpoint` `history_loaded` v najbližšom prepočte. **Návrat:** revert.
