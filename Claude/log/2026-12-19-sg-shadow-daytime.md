# 2026-12-19: sets/games shadow is frozen by the first daytime refreshes

**Observed (#2408):** on all five mornings 15-19 December `challenger_load` was skipped by the 10 GiB memory gate, so the handoff ended with MissingCandidatePredictions and the post-deploy shadow job never ran. The same hourly refresh scores the frozen candidate normally.
**Change:** refreshes between 08:00 and 10:59 Bratislava hand the candidate's predictions to the existing post-deploy job, only with 1.5 GiB free. Cards still freeze once and only before the match starts; matches that start before that are not evaluated. The morning offer path is unchanged. The 07:00 audit now checks the stored result of the last 26 hours instead of a morning job that cannot run.
**Not verified:** the first real daytime run. **Rollback:** revert PR.
