# Task 77-1 — PREPARED

Base inspected: `e14cf4c9f90769cb966735e50e8b2635da66fbb0`; apply only after #1920 is merged and green.
No public offer/KPI/model changes, no provider calls or CDB writes during preparation.

Apply 74-selection-vs-market.patch first. The new flag defaults OFF; set repository variable only with approval. The existing private monthly snapshot archive persists the first eligible capture per betting day; the existing pinned task74 replay evaluates it. No second writer and no additional paid quote request. Eligibility is fair >=55%, raw-model edge 0–6 pp, odds >=1.30, depth >=0.50, both surface >=8, genuine two-book median within 15%, approved competition; preserve VALUE reservation. Missing median is not replaced by a single-book price. Sort by fair/depth/model/event, max 3. No guarantee of two or 60% until settled forward evidence exists.

Tests: `PYTHONPATH=api:scripts:. pytest -q tests/test_selection_v2_shadow.py tests/test_selection_vs_market.py` (full integration pending checkout).
Revert: set BLINQ_SELECTION_V2_SHADOW=false; then reverse 77-1 before 74 if desired. Keep already frozen research evidence.
