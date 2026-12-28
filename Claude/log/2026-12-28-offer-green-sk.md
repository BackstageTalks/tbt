# Slovak offer and results polish

Scope includes #2267 and #2259. The rules editor uses scoped green glass and native checkbox accents. Localized headings, counts, market text, qualification and surface labels preserve API values. The empty Results action has space above it only when available.

Offline checks on 7097a16 plus this diff passed with node --check web/app.js and node tests/mobile_offer_copy.cjs. The same test fails on main. The browser binary was absent. Review at 360, 390 and 1280 px remains pending, including screenshots, computed styles, long text and detail access. Physical phone NEOVERENÉ. No changes to the update notice.

Risk includes legacy CSS specificity and translated strings. Rollback by reverting this PR.
