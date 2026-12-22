# TT competition logos

BlinQ's offer and Results rows use one local, versioned asset map. A row can identify a supported competition by canonical slug or exact name. The existing display payload contains only TT Elite Series and does not carry a league field yet, so legacy rows still display TT Elite Series. Explicit unknown values use a generic TT badge; an unavailable image shows the appropriate initials. No feed, selection, permissions, publishing, or KPI changes.

The project owner supplied the original competition artwork. The local copies were resized to at most 120 px and converted to lossless WebP without redesigning or recoloring the artwork.

| Asset | Competition |
| --- | --- |
| `czech-liga-pro-v2.webp` | Czech Liga Pro |
| `setka-cup-v2.webp` | Setka Cup |
| `tt-cup-v2.webp` | TT Cup |
| `tt-elite-series-v2.webp` | TT Elite Series |

The PNGs show a synthetic Results fixture before and after the change at 390 px and 1440 px, rendered from the actual frontend in Chromium with no production requests. The browser test renders both TT offer and Results, confirms all four local images decode, confirms legacy/unknown cases, and tests the CSS fallback with a simulated 404:

```sh
python tests/browser_tt_league_logos.py
BLINQ_SHOTS=/tmp/tt-shots TT_LOGOS_BEFORE_REF=3338a547 python tests/browser_tt_league_logos.py
BLINQ_SHOTS=/tmp/tt-shots python tests/browser_tt_league_logos.py
```
