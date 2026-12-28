# D1 tennis results offer filter and authenticated receipt UI

Strict optional presentation flag `presentation_flags.tennis_receipt_ui_v1`,
off by default. Results filter includes all, without additions or only
additions. B2 prospective issuance boolean is authoritative; legacy unknown
only appears in All; selection happens after canonical dedup, so no duplicate
or retroactive category reassignment. KPI sample, stats/ROI and visible table
use same filter; today's all-published denominator omitted for subsets.
Added display uses immutable issuance time, not B1 odds wave. Movement
labels need sanitized receipt, a finite timestamp and +/-2 percentage point
threshold. True CLV only from strict receipt, validated numeric odds and
consistent mathematical ratio; average absent until at least 30 verified
samples (within loaded authorized result scope). No raw/private archive is
read in browser; authenticated A2 projection dependency is separate. There
is no prestart offer movement data source enabled by this PR.

5 Node tests pass; actual Chromium 158.0.8127.0 synthetic results fixture
360/390/1280px pass, filters and before/after screenshots. No live source,
paid calls, workflows, writes, or activation. Rollback: leave flag absent.
