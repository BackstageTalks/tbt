# Admin API · provider cards
Group account controls and retain independent settings on refresh. Split Matchstat snapshots by account, keep legacy mixed data out of primary history. Raptor slots follow #2401, ASH is single-account. Slots do not confirm provisioning. No collector schedule or budget change.

Local checks with synthetic data and mocked storage: 32 pools, 10 cards, Chrome at 390 and 1440 px, switch all five groups, edit K, switch D, refresh, submit K. Python snapshot isolation and monthly reset validation. Full CI and production readings pending.

Risk: older clients may render more cards. Deploy receiver before new samples. Rollback by reverting the PR. No stored history removed.
