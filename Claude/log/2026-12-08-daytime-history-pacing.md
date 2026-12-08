# Daytime history pacing

Release cumulative shared spending headroom for history from 11:00 Bratislava. Reach 10,500 at 16:00 and 14,500 at 22:00. Other purposes continue to use their existing allocations. The reservation check runs in the existing ETag transaction. Night and rollover guards retain precedence. External dispatch is still required.

Test: 28 local hour boundaries across winter and summer. Risk: daytime history may stop early when other consumers exhaust the stage. Deploy the budget API for enforcement. Rollback: revert this PR and redeploy the same service.
