# Preserve migrated Wimbledon counts and refilled rates

CDB fill 49007728355 and Matchstat staged import 48980915296 hit the same legacy conversion. Keep explicit counts and validate accompanying rates normally. Legacy count-only input retains its existing treatment.

83 focused tests passed. Local read of history-2023.parquet (SHA256 fe82680408bb16549a99ed9bb2dbfc0c06f36f7c3ca9c284f180b03aaf579a9c) loaded 96,287 records including five dual-field rows. No production writes or provider calls.

Risk is limited to five pinned matches. A missing explicit count still implies legacy format. Revert this PR to restore prior handling (would block current imports). Verify next scheduled fills via remote readback after merge.
