# 2026-12-14 – Hodinový intraday beh

- Zmena: nový `.github/workflows/intraday-refresh.yml` (len workflow_dispatch, volá externý cron každú hodinu). Okno 07–21 Bratislava, preskočí tick ak beží iný `data.yml`, potom dispatchne `data.yml mode=current-refresh` (max_requests default 800, ≤2000; zdieľaný budget platí).
- Prečo: `current-refresh` (#2342 append-only priebežné predikcie) sa doteraz nikdy nespustil.
- Testy: YAML parse; append/cutoff logika už pokrytá testami #2342.
- Riziko: API volania cez deň (≤800/beh); concurrency `tbt-production-deploy` radí behy za sebou.
- Rollback: vypnúť cron alebo zmazať workflow.
- PropLine aces shadow capture ostáva len ranná: je to read-only výskum (do ponuky nejde) a test `test_propline_aces_shadow` to zámerne vynucuje. Esá z reálnych hraníc do ponuky = samostatná úloha.
