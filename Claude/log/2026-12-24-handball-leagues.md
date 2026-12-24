# 2026-12-24: Handball page knows 37 leagues, with own logos and flags

**Change:** names, flags and codes of the 32 leagues HBT adds to its first five. Ž marks women. The competition filter on Results lists only leagues with picks and adds the country, because several leagues share a name.
**Logos:** `web/assets/handball/` holds 302 team and 32 league logos (WebP, at most 96 px, 2 MB together) from Handball Highlights API, whose plan of the owner lists emblems and logos, and own copies of 20 flags. Nothing is linked from another site. `logos.json` maps league and team name to a file and loads only with the handball page. A women's team without a logo shows the one of its club; every other missing logo keeps the initials. Two wrong pictures were left out.
**Server:** unchanged, it accepts any league id.
**Tests:** `tests/browser_handball_page.py` on seven widths.
**Risk:** low, the page is off for members. **Rollback:** revert this pull request.
