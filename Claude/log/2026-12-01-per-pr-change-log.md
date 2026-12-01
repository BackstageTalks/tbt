# C-019: Záznam zmien po jednotlivých PR

- Zmena: nové záznamy majú samostatné súbory; existujúci denník zostáva nezmenený.
- Overenie: offline kontrola git diffu a testy názvu, indexu a nemennosti archívu.
- Riziko: kontrola je lokálny nástroj, sama nie je povinnou GitHub bránou. Pri neúplnej git histórii treba načítať spoločnú bázu.
- Návrat: revert tohto PR obnoví predchádzajúce inštrukcie. Staré záznamy sa nepresunuli.
