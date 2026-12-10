# 2026-12-11 – API zbery: quality_ready first, 2026 pred 2025, retry Shared Budget

**Dôvod:** audit zberov 10.12.2026 – 11 817 volaní, 1,23 M hodnôt, ale len 21 nových
quality_ready zápasov; ~82 % hodnôt išlo do sezóny 2025 (pokrytie 98,9 %), 2026 má 75,9 %.
Zbery prerušovali timeouty/HTTP 503 Shared Budget Service.

**Zmeny**
- `scripts/adaptive_statistics_queue.py`: odmena = 100 × nový quality_ready + 0,05 × hodnota
  (predtým 16 × + 0,75 ×); faktor nepokrytia 1 + 2 × (1 − coverage); recency 2026 1,6 / 2025 1,0;
  riadky už quality_ready (len ace/DF) × 0,35.
- `scripts/download_tennis_history.py`: prior z minulých behov radí podľa quality_ready/call;
  recent_gap radí podľa najnižšieho pokrytia (2026 pred 2025, predtým natvrdo WTA 2025 prvá).
- `api/tbt/providers/shared_budget.py`: HttpReservation opakuje 4× (1/2/4/8 s) pri timeout,
  spojení a HTTP 502/503/504; potom fail-closed ako predtým. Retry môže nadhodnotiť spotrebu
  o 1 rezerváciu (bezpečný smer), nikdy podhodnotiť.

**Testy:** nový `tests/test_adaptive_quality_ready_first.py`; upravený test priority 2025→2026.
Rovnaká množina zlyhaní pred/po (prostredie bez azure-functions), žiadne nové zlyhanie.

**Riziko:** zmena len poradia, nie limitov/zápisov. Ak sa 2026 riadky vyčerpajú (retry_not_due),
baseline 25 % prieskum pokračuje na iných kohortách.

**Rollback:** revert PR.
