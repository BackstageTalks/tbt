# #1974 Comparator generation and #1982 issued-start audit

Build the serving SQLite index once at generation, bind its SHA-256 inside the comparator snapshot and upload both in the same manifest transaction. Morning read-back and deploy verify the saved index. A legacy or missing index degrades the comparator until a compatible generation exists. The comparator-build mode remains an explicit producer. For authorized exact fixtures, use the issued card's probability line and prices on a request-local result; keep the shared player-pair cache independent of entitlements.

Offline parity: 20 distinct archived TOP events, in issuance order starting 25 Nov, zero differences for selection, odds, BlinQ probability, selected model probability and both player probabilities. Match time from the ledger supplied context for this parity replay only. The endpoint regression covers 20 fixture identities, reversed players and both cold and warm cache.

Read-only retrospective (#1982), 25 Nov to 3 Dec 2026 inclusive, Bratislava issuance date, TOP/VALUE/ACES. Ledger asset 825669164 SHA-256 035dcfabbd2cb9a73df64e35b2e07deae9910dfaa047490751f6c91abeab4377 matched manifest asset 828671486. Of 25 TOP publications, 5 had a verified future scheduled start, 0 were confirmed at/after start, and 20 had unknown starts. No VALUE or ACES issuance in scope in this ledger. Detailed IDs stay in the local report. No production dispatch or release changes.

Rollback: revert this PR. Existing raw comparator snapshots remain readable by the previous deploy code.

4 December parity regression: index schema 3 dropped global feature flags and tour/surface quality baselines. Schema 4 stores feature-state metadata alongside the existing pair partitions. Old indexes are rejected; generation creates the replacement. The regression checks the full feature vector with point-weighted serve observations and an active prior. On release asset 830555364 (SHA-256 857c16c4a4e4cfe3dc5a0f885db33f94ebf9a0784003d42eb22deb17081c50e2), the fixed-time source/index probabilities changed from 0.550343/0.574220 to 0.550343/0.550343, with matching winner. No deployment.
