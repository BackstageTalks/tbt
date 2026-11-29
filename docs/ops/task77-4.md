# Task 77-4 — PREPARED

Base inspected: `e14cf4c9f90769cb966735e50e8b2635da66fbb0`; apply only after #1920 is merged and green.
No public offer/KPI/model changes, no provider calls or CDB writes during preparation.

Existing code limits candidate samples to 10 each and genuine public priced projection to odds >=1.50 with exact player O/U contract and verified source. Local model lines cannot count as real-book prices. Provider archive coverage, event/player identity, quotes, sample depth, probability/EV and odds may all limit volume; no measured per-stage live counts yet. Reuse existing private PropLine milestone snapshot (not public player O/U publication); experiment compares 10/1.50 control vs 8/1.50, 10/1.40 and 8/1.40, unchanged probability and EV research gates, at most 3 and one per match. Never fabricates quote or changes official filters; no new provider call. Flag OFF; existing PropLine research capture must also be enabled and valid. A true 2–3 real odds offer is not guaranteed; variants require forward settlement/replay before promotion.

Tests: `PYTHONPATH=api:scripts:. pytest -q tests/test_aces_v2_shadow.py tests/test_propline_aces_shadow.py`.
Revert: turn BLINQ_ACES_V2_SHADOW=false; reverse patch if desired. Retain frozen research snapshots.
