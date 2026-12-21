# BlinQ Hádzaná: pilot Bundesligy

The static `/hadzana/` page intentionally publishes no picks. Never use fixture, historical, or inferred prices as live quotes. The following is a future contract, not an implemented feed.

## Separate inputs

- Use the existing BlinQ concepts of a dated offer, market evidence, validation and settlement. Do not copy tennis feature definitions, selection thresholds, or jobs.
- Keep a handball event ID, league/season, stable home/away team IDs, scheduled UTC start, and official regulation-time final score. Preserve the draw outcome and distinguish corrections, postponements, cancellations and extra-time markets.
- Pin each forecast to event ID, market/settlement scope, generation UTC, input cutoff UTC, and model version. Freeze forecasts before start; no same-match scores or later quotes in any feature.
- Record bookmaker, market, observed UTC and offered decimal price per outcome. Match deterministic IDs and pre-start timestamps; apply an independently chosen freshness threshold. Do not serve a pick if essential fields are missing, ambiguous, stale, or cannot be joined.

## TOP and Góly O/U

- **TOP (1X2):** only a validated candidate with a full home/draw/away probability distribution and all three matching prices. Chronologically calibrate a model that includes draws rather than repurposing the existing non-draw Elo as a 1X2 model.
- **Góly O/U:** predict the regulation-time total-goal distribution from earlier results; show the projection, exact provider line, and same-snapshot prices on both sides. Integer totals can push when the total equals the line; score these separately from wins, losses and voids. Do not estimate O/U from winner-only data or interpolate prices for a missing line.
- Validate both markets chronologically on the same eligible matches, quote snapshot rules and realistic settlement. Before using TOP publicly, test incremental performance against a market baseline, record sample size and uncertainty, and require explicit owner approval for activation. A better hit rate alone does not establish a better yield.
