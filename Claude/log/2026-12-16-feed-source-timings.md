# Authenticated opt-in feed timings

Source durations are elapsed milliseconds inside each parallel worker. Merge measures just the call after successful archive retrieval. Existing cumulative stage times and payload size counters keep their meaning. Parallel durations overlap and must not be added to estimate request latency.

First verified feed entry includes ordinary, Results and traced builder entries in this imported module. Module age is measured from import, including elapsed request time. These signals distinguish first-use versus repeat feed work. Confirm actual host cold starts with authorized platform telemetry; another route may already have warmed the worker. No user or worker identifier is emitted.

123 representative tests passed locally, including deterministic worker clocks, storage failure, unauthorized trace and untraced response comparisons. No production measurement. Revert this diagnostic commit for rollback.
