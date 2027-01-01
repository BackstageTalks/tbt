# Comparator format isolation
Require an explicit matching maximum set count before applying issued probabilities, odds, clay hall or other fixture context. Stacked on #2841. No model changes.
Local verification on the proposed diff included 28 passing tests across comparator card, browser card, UX, contract and cache, plus node --check. Synthetic 5-set comparison retained 55% instead of taking 72% from a 3-set offer.
Risk: incomplete or conflicting feed rows suppress the fixture context. Verify coverage before release. Revert this change to roll back.
