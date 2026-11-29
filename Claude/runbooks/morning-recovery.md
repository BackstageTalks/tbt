# Ranná obnova ponuky
Všetky časy sú Europe/Bratislava. Výsledok over v krokoch „Verify actual serving feed SHA“ a „Confirm exactly deployed prediction publication“ v data.yml. Zelený dispatch označuje iba prijatie požiadavky.

| Situácia | Postup |
|---|---|
| 06:50 bez potvrdenia | Otvor morning-deadline.yml. Watchdog porovná živý readback a súkromný dnešný feed. Pri dnešnej pripravenej generácii spustí data.yml mode=deploy-current s väzbou na ráno. Pri starej alebo nepoužiteľnej generácii spustí morning-refresh.yml s force=true. |
| Scheduler mešká | V Actions spusti workflow „BlinQ 06:50 morning recovery“ na main cez Run workflow. Pred 06:50 sa recovery nevykoná. Skontroluj už bežiace child runy a ich názov obsahujúci recovery-YYYY-MM-DD. |
| Git refs 409/422/5xx | Sleduj readback vlastníka. Po troch neúspešných vytvoreniach prezri súkromný lock tag, SHA a vlastnícky run. Aktívneho vlastníka nechaj dokončiť. Pri osirotenom zámku použi existujúci postup overenia vlastníctva. |
| Chybný historický výsledok | V logu vyhľadaj result_quarantine. ID, index a dôvod umožnia dohľadať položku v privátnom ledgeri. Balík, evidence aj confirm musia vyradiť rovnaký riadok. |
| Zlyhanie upcoming/TOP, checksum alebo evidence | Zastav opakovanie rovnakej generácie. Preskúmaj presnú chybu a porovnaj ledger s feedom. Po oprave vytvor nový platný feed. |
| Peak nad 10 GiB alebo chyba shadow | Skontroluj warning a ďalej sleduj potvrdenie hlavnej ponuky. Pri ukončení procesu operačným systémom rozhodne watchdog podľa posledného pripraveného feedu. |
| 07:30 bez platnej ponuky | Otvor URL z admin alertu, over výsledok deployu a dostupnosť Azure, GitHubu, tokenov a zámku. Pri dostupnom dnešnom feede uprednostni deploy-current. Inak po kontrole bežiacich recovery runov spusti jeden force refresh. Vydanie over cez readback a striktné confirm. |
| Telegram admin nedostupný | Skontroluj Actions warning a konfiguráciu secrets TELEGRAM_ADMIN_BOT_TOKEN a TELEGRAM_ADMIN_CHAT_ID (súkromný admin chat). Primárna publikácia na odoslanie alertu nečaká. |

Na návrat odstráň zmeny úlohy 68 alebo použi opačný patch na rovnakom základe. Úpravy #1915 sú v kumulatívnej verzii pre main zahrnuté. Pre samostatný návrat 68 nad #1915 použi postup v sprievodnom reporte.

## Kontrola cien
V logu primary_match_winner_enrichment rozlíš provider_call_attempts, cache_hits, stopped_on_budget, error_types a unavailable_reasons. Porovnaj ich s primary_odds_prefetch a počtom zostávajúcich volaní. Riadok morning_winner_sources počíta jedinečné zápasy ponuky podľa pozorovaného zdroja. Pre TOP a Value vyžaduj provider_id=1. PropLine medián slúži pri víťazovi ako referencia a pri ostatných podporovaných trhoch môže doplniť chýbajúci kurz.
Pri nízkom pokrytí porovnaj hodiny zachytenia s časom poskytovateľa, identitu strán a kompletnosť oboch cien. Pri >20 % odchýlke prezri klasických bookmakerov a ceny hráča. Alert nemení prah výberu. Po 06:50 watchdog pošle zastaranú generáciu do obmedzeného force refreshu. Každé opakovanie HTTP sa ráta do stropu. Ak je nedostupný aj nový kurz, nevydáva sa nový TOP/Value tip za túto cenu. Už vydaný záznam ostáva v ledgeri. Po 07:30 sleduj admin alert o meškaní alebo chýbajúcom potvrdení.
