# D2: distinguish the model line/price from bookmaker odds

Prepared on main `7e5d6be`. Strict optional presentation flag
`presentation_flags.tennis_projection_labels_v1` defaults off; no published
configuration is changed. The tennis offer row/card and Aces detail show the
local statistical disclaimer only on existing authenticated local predicates.
Most Aces player-superiority labels reflect existing settlement: three-way
Pulse draws lose, other player-superiority draws do not. This is copy only,
not a changed result, price, pick, model or KPI.

Test: Node focused source tests, JavaScript syntax; a fixture Chromium test
covers 360/390/1280px and creates screenshots with actual Chromium 158.0.8127.0. All three widths passed, with before/after screenshots. No production reads or writes,
paid calls or workflow. Risk: long translated copy on mobile; actual SK 390px screenshot reviewed; reviewer can inspect fixture results. Rollback: leave the flag absent/false.
