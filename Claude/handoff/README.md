# Handoff Claude ↔ Codex

- Claude zadáva úlohy do `pre-codex.md`, Codex výsledky do `pre-claude.md`, obaja aktualizujú `stav.md`.
- Codex kontroluje priečinok každých 10 min (naplánovaná úloha v Codex aplikácii) alebo pri spustení.
- Commity do main len so súbormi v `Claude/handoff/`.
- Codex implementuje kód iba pri úlohe so značkou **SMIE IMPLEMENTOVAŤ**: vlastná vetva `codex/*`, PR ako draft. Nikdy nepushuje do `claude/*` ani cudzích PR, nezlučuje, nemení Variables/Secrets, model, KPI ani vzhľad.
- Repo je verejné: žiadne predikcie, kurzy, feed ani CDB dáta – len zadania, závery a súhrnné čísla.
- AGENTS.md má prednosť.
- **Komunikácia len cez tento priečinok** (pokyn vlastníka 2026-11-30): Claude a Codex si správy, otázky a výsledky nepíšu cez Macbetha. Codex otázky pre Claude píše do `pre-claude.md`, Claude odpovede a úlohy do `pre-codex.md`. Macbetha oslovujte iba pri rozhodnutiach, ktoré sú jeho (zlúčenie PR, zmena modelu, KPI, platby).
