"""Offline regression for #2222; no provider/network or private fixtures."""
import json
import unittest

from scripts import health_morning as health


DAY = "2026-12-27"
JOB = "Post-deploy point model and SG shadow"
CORE = "Run /usr/bin/time -v python scripts/point_shadow_job.py"
DEPLOY = "Deploy current prediction generation"
MISSING = "Post-deploy point shadow: očakávaný job chýba alebo bol preskočený"
BAD_JOB = "Post-deploy point shadow: job zlyhal"
BAD_STEP = "Post-deploy point shadow: krok zlyhal"
NO_STEP = "Post-deploy point shadow: chýba potvrdenie kroku"


def line(msg, job="pipeline"):
    return f"{job}\tstep\t2026-12-27T04:30:00Z {msg}"


def board():
    return line("BLINQ_SERVING_READBACK " + json.dumps({
        "target_offer_day": DAY, "betting_day": DAY, "status": "verified",
        "stale": False, "visible_counts": {"top_daily_picks": 1}
    }), DEPLOY)


def handoff(offered=0, matched=0):
    return line("BLINQ_SG_HANDOFF " + json.dumps({
        "sets": {"offered": offered, "matched_event": matched},
        "games": {"offered": 0, "matched_event": 0},
    }))


def stopped(reason, warning=False):
    row = {"BLINQ_SG_HANDOFF": {"phase": "transfer", "reason": reason}}
    row.update({"warning": "point_model_shadow_failed"} if warning else {"notice": "Point shadow handoff skipped"})
    return line(json.dumps(row))


def deploy(conclusion="success"):
    return {"name": DEPLOY, "status": "completed", "conclusion": conclusion}


def consumer(conclusion="success", step="success", steps=True):
    job = {"name": JOB, "status": "completed", "conclusion": conclusion}
    if steps:
        job["steps"] = [{"name": CORE, "status": "completed", "conclusion": step}]
    return job


class TestPointShadowConsumerHealth(unittest.TestCase):
    def finding(self, *rows, jobs):
        return health.morning_findings("\n".join([board(), *rows]), jobs, DAY)

    def test_explicit_job_failure_is_not_hidden_by_healthy_offer(self):
        for conclusion in ("failure", "cancelled", "timed_out"):
            with self.subTest(conclusion=conclusion):
                self.assertEqual(self.finding(jobs=[deploy(), consumer(conclusion)]), {BAD_JOB})

    def test_job_continue_on_error_success_still_checks_steps(self):
        self.assertEqual(self.finding(handoff(), jobs=[deploy(), consumer(step="failure")]), {BAD_STEP})
        job = consumer(step="skipped")
        job["steps"].insert(0, {"name": "Run dependency setup", "conclusion": "failure"})
        self.assertEqual(self.finding(handoff(), jobs=[deploy(), job]), {BAD_STEP})

    def test_zero_candidate_handoff_is_expected_base_job(self):
        # The producer stages a base point snapshot even when no eligible SG.
        for jobs in ([deploy()], [deploy(), consumer("skipped", steps=False)]):
            self.assertEqual(self.finding(handoff(), jobs=jobs), {MISSING})

    def test_nonzero_handoff_missed_job(self):
        self.assertEqual(self.finding(handoff(3, 2), jobs=[deploy()]), {MISSING})

    def test_successful_job_and_core_step_zero_candidates_is_healthy(self):
        self.assertEqual(self.finding(handoff(), jobs=[deploy(), consumer()]), set())

    def test_disabled_outside_window_and_memory_skip_are_not_consumer_failures(self):
        for reason in ("disabled", "outside_window", "memory_gate", "low_memory", "memory_unavailable"):
            with self.subTest(reason=reason):
                self.assertEqual(self.finding(handoff(), stopped(reason), jobs=[deploy(), consumer("skipped", steps=False)]), set())

    def test_existing_memory_warning_is_preserved(self):
        memory = line(json.dumps({"warning": "morning_memory_budget", "skipped": "point_handoff"}))
        self.assertEqual(self.finding(memory, stopped("memory_gate"), jobs=[deploy(), consumer("skipped", steps=False)]), {"point_handoff preskočený"})

    def test_positive_marker_precedes_upload_so_later_producer_failure_cancels_expectation(self):
        self.assertEqual(self.finding(handoff(3, 2), stopped("RuntimeError", True), jobs=[deploy(), consumer("skipped", steps=False)]), set())

    def test_no_sg_context_after_successful_base_stage_is_expected(self):
        self.assertEqual(self.finding(stopped("no_sg_context"), jobs=[deploy()]), {MISSING})

    def test_deploy_intentionally_superseded_or_failed_does_not_expect_consumer(self):
        for marker in ("##[notice]Skipping deployment: this data workflow started on old but main is now new.",
                       "##[warning]Skipping old data-redeploy old: main is now new."):
            with self.subTest(marker=marker):
                self.assertEqual(self.finding(handoff(), line(marker, DEPLOY),
                                              jobs=[deploy(), consumer("skipped", steps=False)]), set())
        self.assertEqual(self.finding(handoff(), jobs=[deploy("failure"), consumer("skipped", steps=False)]), set())

    def test_no_handoff_no_consumer_does_not_invent_error(self):
        self.assertEqual(self.finding(jobs=[deploy()]), set())
        self.assertEqual(self.finding(jobs=[deploy(), consumer("skipped", steps=False)]), set())
        self.assertEqual(self.finding(handoff(1, 2), jobs=[deploy()]), set())

    def test_success_without_core_step_is_unconfirmed_not_success(self):
        for job in (consumer(step="skipped"), consumer(steps=False),
                    {"name": JOB, "status": "completed", "conclusion": "success", "steps": []}):
            self.assertEqual(self.finding(handoff(), jobs=[deploy(), job]), {NO_STEP})

    def test_group_is_per_run_and_recovery_cannot_hide_actual_failed_step(self):
        # Same exact parent; first refresh produces input but consumer fails,
        # later deploy recovery does not itself stage new input.
        runs = [{"databaseId": 2, "displayTitle": "BlinQ morning refresh 10", "status": "completed"},
                {"databaseId": 1, "displayTitle": "BlinQ morning refresh 10", "status": "completed"}]
        logs = {1: "\n".join([line("  MODE: refresh"), handoff(), board()]),
                2: "\n".join([line("  MODE: deploy-current"), board()])}
        data = {1: [deploy(), consumer(step="failure")],
                2: [deploy(), consumer("skipped", steps=False)]}
        self.assertEqual(health.morning_group_findings(runs, logs.__getitem__, data.__getitem__, DAY), {BAD_STEP})
        # Conversely a stale first producer is intentionally skipped, not
        # converted to missing consumer by combining independent job inventories.
        logs[1] += "\n" + line("##[warning]Skipping old data-redeploy old: main is now new.", DEPLOY)
        data[1] = [deploy(), consumer("skipped", steps=False)]
        self.assertEqual(health.morning_group_findings(runs, logs.__getitem__, data.__getitem__, DAY), set())

    def test_jobs_unavailable_does_not_discard_verified_offer_log(self):
        runs = [{"databaseId": 1, "displayTitle": "BlinQ morning refresh 10", "status": "completed"}]
        def unavailable(_):
            raise OSError("job metadata unavailable")
        log = "\n".join([line("  MODE: refresh"), board()])
        self.assertEqual(health.morning_group_findings(runs, lambda _: log, unavailable, DAY), {"Nedostupné podklady ranného behu"})

    def test_actual_27_dec_counter_and_step_shape_no_new_alarm(self):
        # Sanitized aggregate shape from run52049575111 / job160964231715.
        # This verifies the actual zero-SG handoff and consumer success shape,
        # not a claim that the earlier pre-cutover offer readback was current.
        realish = line('BLINQ_SG_HANDOFF {"sets": {"offered": 0, "matched_event": 0}, "games": {"offered": 0, "matched_event": 0}}')
        self.assertEqual(self.finding(realish, jobs=[deploy(), consumer()]), set())


if __name__ == "__main__":
    unittest.main()
