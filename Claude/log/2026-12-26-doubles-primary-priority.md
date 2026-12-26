# Doubles: primary H2H before optional PropLine fallback

Current refresh asked PropLine for eligible doubles before API PRO, so the secondary event market/odds calls could be redundant even when primary returned a complete price later. Move the identical guarded doubles-primary block after all existing singles primary work, before the secondary sweep. A complete primary price is then recorded in the existing covered-market map. The secondary provider still fills an actual miss; explicit market-guard shadow remains unchanged. No model, thresholds, source parser, caps, scheduling, canonical data or offer scope changes.

Offline exact-source and mocked-provider checks verify primary-before-secondary, both primary hit and miss, and unchanged optional market-guard shadow. Real provider yield/savings not measured; no live calls. Risk: optional market-shadow diagnostics now run after doubles primary, but use singles only. Revert this commit to restore existing order.
