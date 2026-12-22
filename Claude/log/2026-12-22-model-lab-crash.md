# Admin: Model Lab sa znova otvorí

- **Problém:** na produkcii 22. 12. 2026 hodil Model Lab `ReferenceError: fmtStamp is not defined`, len čo prišiel čas publikovanej ponuky. Karta sa nevykreslila a na obrazovke ostala predošlá.
- **Príčina:** pomocník na dátum bol lokálny v časti Kalibrácia, používa ho však aj Model Lab.
- **Oprava:** jedna spoločná funkcia. Test Model Labu mal namiesto pomocníka atrapu, preto chybu nevidel; teraz používa skutočnú funkciu z `app.js`.
- **Riziko a návrat:** len zobrazenie v Admine, revert PR.
- **Overenie (lokálne, bez produkcie):** `node tests/test_admin_model_lab_panel.js` na pôvodnom `app.js` padne, s opravou prejde. Prešli aj `test_admin_training_panel.js`, `test_admin_721_ux.cjs`, `test_admin_722_shadow_ux.cjs` a `tests/browser_admin_split.py`. Oprava na produkcii ešte nie je overená, čaká na nasadenie.
