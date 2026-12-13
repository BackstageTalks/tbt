# Obnovenie cache členských avatarov

- Zmena: `avatarAssetSrc` verzia `?v=20261212` → `?v=20261213`, aby sa po výmene obrázkov (7ee15cf) načítali nové avatary aj z cache prehliadača.
- Test: CI `checks`.
- Riziko: žiadne, len parameter URL.
- Rollback: revert tohto PR.
