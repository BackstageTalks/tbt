PropLine stats harvest stopped after 40 consecutive players without a new CDB cell (no_gain_40), leaving ~800 requests per supplemental key B/M/K/D unused before the 01:00 reset. Raise MAX_MISSES to 400 so the run continues until quota, run cap or reset window. Unproductive players are still parked in cooldown. Production key PROPL is untouched; CDB writes stay NULL-only with read-back.

Offline tests test_propline_stats_harvest 12/12 passed. Risk: more calls to players without detailed stats, but that quota expires at reset anyway. Rollback: revert MAX_MISSES to 40.
