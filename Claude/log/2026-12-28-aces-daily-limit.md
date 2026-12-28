# Aces and most aces: the surest picks of the day

Owner decision of 28 December: from 60 %, at most five a day in each market by confidence, most aces with a gap of 1.5.

- New settings in Admin → Ponuka → Esá, both off by default: `TBT_ACES_DAILY_LIMIT` and `TBT_MOST_ACES_MIN_GAP`.
- Applied right before publication over the whole betting day. Picks already issued count and always stay.
- A match too close to its start to be published takes no place.
- The separate Telegram message "VIAC ES" (last sent on 10 November) reads the aces cards and does not use the gap.
- Projection, confidence, prices, double faults and the private candidate record are unchanged.
- Issued picks since September, settled, first five a day by confidence: aces 83.1 % against 81.7 % for all, most aces with the gap 88.8 % against 81.2 %. Chosen on the same picks, so expect less live.

Offline tests cover off, both limits, several runs a day and other markets. No run, provider call or CDB write. Rollback: set both to 0 or revert.
