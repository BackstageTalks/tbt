# BlinQ iQ startup and installation icon

- Replace the two-chicken boot artwork with the same five-second iQ tennis-ball animation in browser and standalone app. Keep the existing browser backdrop; use the portrait artwork only for a narrow standalone portrait display. Respect reduced motion and do not delay completion.
- Replace only the WebP at the canonical manifest icon path `/assets/blinq_app.webp` with the owner's 512 × 512 iQ artwork. Application identity, favicon, manifest icon contract and push notification icon references remain unchanged.
- Local proof: browser installation script and repository contract audit passed with the replacement. Chromium decoded the canonical WebP; its decoded RGB pixels match the supplied JPEG. Before/after icon preview screenshots at 390 × 844 and 1440 × 900 CSS px are under `docs/qa/`. Those are browser previews, not native Android launcher captures.
- Existing Android installation refresh and native presentation were not tested. No merge or deploy. Before release, require independent review, required checks and owner approval of the exact revision.
- Rollback: revert the asset commit for the installation icon, or revert this PR for the entire startup change.
