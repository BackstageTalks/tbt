# TT: „ešte nevypísaný“ namiesto pomlčky

**Zmena:** Keď TT predikcia nemá kurz a zápas ešte nezačal, stĺpec Kurz, bublina Detail a Výsledky ukážu „ešte nevypísaný“ (EN „not listed yet“, CZ „ještě nevypsaný“). Po začiatku zápasu alebo pri vyradenej predikcii ostáva „—“. Výber predikcií, kurzy ani API sa nemenia.

**Testy:** `tests/browser_tt_page.py` (320 až 1440 px), `tests/test_tt_cards.py`.

**Riziko:** Nízke, ide len o text.

**Rollback:** revert tohto PR.
