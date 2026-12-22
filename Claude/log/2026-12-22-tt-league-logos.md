# 2026-12-22: local table-tennis competition logos

**Change:** The TT offer and Results rows now share a local allowlist for Czech Liga Pro, Setka Cup, TT Cup and TT Elite Series. The four versioned WebP assets use the project owner's supplied competition artwork, resized and encoded as lossless WebP. Rows without a competition retain the legacy TT Elite Series display, while unrecognized competitions show the generic TT badge. Failed asset requests show the competition's text initials. No data, prediction, KPI, access-rule, workflow or publishing changes.

**Tests:** Chromium exercised both TT routes with synthetic rows at 390 px and 1440 px, confirmed all four images decoded from local paths, and simulated a missing logo. The browser check also covers unlabeled legacy rows, unrecognized competitions, and mobile overflow. Before/after evidence and reproduction commands are in `docs/evidence/2026-12-22-tt-league-logos/`.

**Risk:** The current live TT feed only carries legacy TT Elite Series rows. Other logos appear only with a recognized league name or slug; this patch does not add feed coverage. A failed asset lookup affects presentation only.

**Rollback:** Revert the TT logo change and its asset files together, then use the existing frontend release path. The earlier TT text badge remains available on the pre-change release; no data rollback is required.
