# D3 small UI leftovers (2259, 2275, 2305)

Default-off `presentation_flags.small_ui_leftovers_v1`: comparator title
translations, two-row footer with install/language controls in the first
row, and targeted short system notices outside the offer. Long paragraphs,
legal copy, dates and multi-sentence strings retain punctuation. No change
to TT/HB result or KPI logic, models, entitlements, or live configuration.

Node: 4 focused tests pass. Actual Chromium 158.0.8127.0: 360, 390, 1280px,
long install translation and hidden install, no overlap; synthetic before/
after screenshots. JS syntax and diff check. No paid calls or workflow.
Rollback: leave flag absent/false.
