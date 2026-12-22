# Admin: Model Lab sa znova otvorí

- **Problém:** na produkcii 22. 12. 2026 hodil Model Lab `ReferenceError: fmtStamp is not defined`, len čo prišiel čas publikovanej ponuky. Karta sa nevykreslila a na obrazovke ostala predošlá.
- **Príčina:** pomocník na dátum bol lokálny v časti Kalibrácia, používa ho však aj Model Lab.
- **Oprava:** jedna spoločná funkcia. Test Model Labu mal namiesto pomocníka atrapu, preto chybu nevidel; teraz používa skutočnú funkciu z `app.js`.
- **Riziko a návrat:** len zobrazenie v Admine, revert PR.
