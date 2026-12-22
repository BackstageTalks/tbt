# TT competition logos

BlinQ's offer and Results rows use one local, versioned asset map. A row can identify a supported competition by canonical slug or exact name. The existing display payload contains only TT Elite Series and does not carry a league field yet, so legacy rows still display TT Elite Series. Explicit unknown values use a generic TT badge; an unavailable image shows the appropriate initials. No feed, selection, permissions, publishing, or KPI changes.

| Asset | Source / treatment |
| --- | --- |
| `czech-liga-pro-v1.svg` | [Liga Pro's website](https://tt.league-pro.com/en), standalone header symbol. |
| `tt-cup-v1.svg` | [TT Cup header artwork](https://ttcup.com/static/assets/img/logo/desktop-short.svg), retaining only the logo's paint styles and paths. |
| `tt-elite-series-v1.webp` | [Official website logo](https://www.tt-series.com/wp-content/themes/ttes-next-gen/assets/logo.png), reduced to a 104 px lossless WebP. |
| `setka-cup-v1.svg` | Original BlinQ-style SC identifier. It is not the official Setka Cup logo. |

The PNGs show a synthetic Results fixture before and after the change at 390 px and 1440 px, rendered from the actual frontend in Chromium with no production requests. The browser test renders both TT offer and Results, confirms all four local images decode, confirms legacy/unknown cases, and tests the CSS fallback with a simulated 404:

```sh
python tests/browser_tt_league_logos.py
BLINQ_SHOTS=/tmp/tt-shots TT_LOGOS_BEFORE_REF=3338a547 python tests/browser_tt_league_logos.py
BLINQ_SHOTS=/tmp/tt-shots python tests/browser_tt_league_logos.py
```
