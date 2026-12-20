# Consistent Admin membership tier names (#2464)

- Admin display now derives membership names from the existing Bronze–Diamond map: monthly performance controls/tables/charts, accounts/expiry/activity, project groups, INFO/LIVE, permissions and daily preview, membership cards, and Telegram minimums.
- Internal IDs, plan durations (including the Platinum 180-day guard), entitled rows, audience selectors, KPI computations, existing editable card copy and separate FREE Telegram output are unchanged. No migration or backfill is required.
- Offline Chromium 131 verified the new labels and original option values, custom text preservation, Settings and activity (390/768/1280/1440 px), account filtering (390/1024/1280/1440/1920 px), and monthly Results parity. Before/after synthetic captures: Accounts and Monthly performance at 390/1440 px.
- Risk is limited to displayed text and responsive fit; authenticated production Admin was not tested. No production service was called. Rollback: revert this source-only commit.
- Review fix: the deployed Admin is a split bundle with an explicit list of shared names; it now receives `adminTierLabel` and `memberTiers`. Without them Admin would not open after deploy.
