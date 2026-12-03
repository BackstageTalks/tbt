# 2026-12-03 — market-anchor shadow: privacy and admission gate (#2024, Codex review of #2039)

**Change**
- `.github/workflows/market-anchor-shadow.yml`: no artifact upload; metrics JSON is
  written only to private `BackstageTalks/tbt-data` under `research/market-anchor-shadow/`
  via the existing `TBT_DATA_GH_TOKEN` contents-API pattern (no new secret). Fails closed
  before computing if the destination is unreachable, not private or not writable, and
  after writing if the read-back differs. Public job summary: status, ledger digest prefix,
  admission counts only.
- `scripts/market_anchor_shadow.py`: nothing on stdout; `--out` (private) and `--public-out`
  (counts-only markdown). Small-cell suppression: any group with n < 50 → `"suppressed"`;
  a section/competition segment is reported only if it AND its complement both have n ≥ 50
  (blocks differencing between overlapping filters). Admission gate: frozen issuance
  snapshot of the same event, complete two-way pair from one provider, same capture time,
  capture ≤ issued_at < scheduled start (tz-aware), selection in the pair; fair probability
  and odds re-derived from the pair (stated value must agree within 0.005). Rejections are
  counted per reason.

**Tests**: `cd tests && python -m unittest test_market_anchor_shadow` — 20 tests OK (admission
reasons, suppression, complement rule, public/private formats, CLI prints nothing, workflow
has no artifact).

**Risk**: not yet run against the real ledger; legacy publications without
`two_way_match_winner` evidence will be rejected (visible in counts). Date-window
dispatch inputs remain an operator-controlled differencing channel, but outputs are private.

**Rollback**: revert this PR; the workflow has never run.
