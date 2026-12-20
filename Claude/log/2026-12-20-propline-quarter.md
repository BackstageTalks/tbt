# PropLine opt-in quarter-hour saves

Default collection unchanged. Optional quarter_hour dispatch caps the run at 12 five-minute slots and checkpoints the same cumulative file after slots 3, 6 and 9. Final save stays mandatory. Checkpoint availability records successful return time, not observation time. For the last batch readers must use actual archive availability. No changes to selection or serving.

Offline simulation verified 12 calls, four cumulative writes and one base. A seven-decision December timing simulation using historical starts and a one-minute availability margin estimated median latest board age 15.8 to 12.6 minutes. No accuracy claim. More GitHub writes and longer runner occupancy, no added sports calls vs 12-slot dispatch. Leave input off or revert to roll back.

PROPL_QUARTER_HOUR=true also enables the trial for external 12-slot dispatches. Clear that variable to roll back. Other dispatch sizes remain unchanged unless explicitly requested.
