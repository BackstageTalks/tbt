# Daytime history pacing

Release cumulative shared spending headroom for history from 11:00 Bratislava. Reach 10,500 at 16:00 and 14,500 at 22:00. Other purposes continue to use their existing allocations. The reservation check runs in the existing ETag transaction. Night and rollover guards retain precedence. External dispatch is still required.

Test: 28 local hour boundaries across winter and summer. Risk: daytime history may stop early when other consumers exhaust the stage. Deploy the budget API for enforcement. Rollback: revert this PR and redeploy the same service.

## External daytime dispatch

Update the existing daytime cron-job.org entry in place when activating this PR. Use timezone `Europe/Bratislava`, every day, minute 0, hours 13 through 21 inclusive (`0 13-21 * * *`). This schedules nine starts. The 21:00 run may finish later under existing collector cutoffs. The spend ceiling still reaches 14,500 at 22:00; there is no 22:00 scheduled start.

cron-job.org schedule object:

```json
{"timezone":"Europe/Bratislava","hours":[13,14,15,16,17,18,19,20,21],"minutes":[0],"mdays":[-1],"months":[-1],"wdays":[-1]}
```

Keep the existing authenticated POST to `https://api.github.com/repos/BackstageTalks/tbt/actions/workflows/cdb-fill.yml/dispatches` and use this body:

```json
{"ref":"main","inputs":{"lane":"auto","max_requests":"3000","dry_run":"false"}}
```

Replace overlapping daytime ticks on activation. Verify the next scheduled executions in local time and check the first actual Actions run and usage readback.

Queue overlapping hourly dispatches in the existing cdb-fill concurrency group. Wait for the canonical lock up to four hours or the original window cutoff, whichever is earlier. Refresh budget and feed after acquisition and retain owner-only cleanup. Validate against actual production contention after deployment.
