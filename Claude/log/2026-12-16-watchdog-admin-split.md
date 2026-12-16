# Watchdog: poznať rozdelený admin

- **Problém:** po #2405 (`d5c6bbb`) watchdog 49791759534 hlásil „asset manifest does not cover every source script/stylesheet“, hoci nasadenie aj jeho vlastné overenie prešli. Očakávané súbory skladal bez `split_admin.py`.
- **Zmena:** očakávaná verzia sa zostaví skriptom z nasadeného commitu. Navyše sa overujú tri súbory, ktoré sa načítajú až v admine.
- **Hranica dôvery:** SHA pochádza zo živého webu. Skript sa spustí, iba ak je commit súčasťou histórie `main`, v dočasnom priečinku, v izolovanom režime Pythonu a bez premenných prostredia. História sa číta priamo z `main`, nie z aktuálneho checkoutu, a job beží iba na `main`. Checkout watchdogu neukladá prihlasovacie údaje.
- **Overenie:** test s reálnym webom, zmeneným súborom, starším commitom aj históriou Gitu. Kontrola ostáva prísna.
- **Riziko:** nízke, mení sa len čítacia kontrola. **Návrat:** revert tohto PR.
