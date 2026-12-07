"""Ranný TG sa nesmie odoslať pred dokončením relevantného deploymentu."""
from datetime import datetime, timezone

import pytest

from telegram_publication_barrier import (
    assess_publication_deployment, verify_live_publication_barrier,
)

GENERATED = "2026-11-17T05:01:00.000201+00:00"


def run(id_, created="2026-11-17T05:19:33Z", status="in_progress"):
    return {"id": id_, "created_at": created, "head_branch": "main", "status": status}


def job(status="in_progress", conclusion=None, completed=None,
        name="Deploy current prediction generation"):
    return {"name": name, "status": status, "conclusion": conclusion,
            "completed_at": completed}


def data_state(*jobs, created="2026-11-17T05:19:33Z", status="in_progress", run_id=44023302604):
    return {"data.yml": [{"run": run(run_id, created, status), "jobs": list(jobs)}],
            "ci.yml": []}


def test_actual_incident_reproduced_deploy_in_progress_while_tg_sends():
    # 05:20:56 preflight 5 TOP, 05:21 TG 3 TOP, 05:22:36 live web 5 TOP.
    state = data_state(job(status="in_progress"))
    with pytest.raises(RuntimeError, match="still running"):
        assess_publication_deployment(state, GENERATED)


def test_successful_latest_deploy_is_required_before_daily_tg():
    state = data_state(job(status="completed", conclusion="success",
                           completed="2026-11-17T05:23:24Z"),
                       status="completed")
    assert assess_publication_deployment(state, GENERATED) == {
        "status": "final_deployment_verified",
        "workflow": "data.yml", "run_id": 44023302604,
        "feed_generated_at": "2026-11-17T05:01:00.000201+00:00",
    }


def test_failed_newer_deploy_is_not_hidden_by_older_success():
    data = data_state(job(status="completed", conclusion="success",
                          completed="2026-11-17T05:23:24Z"),
                      status="completed")
    data["data.yml"].insert(0, {"run": run(9, "2026-11-17T05:25:00Z", "completed"),
                                   "jobs": [job(status="completed", conclusion="failure",
                                                completed="2026-11-17T05:26:00Z")]})
    with pytest.raises(RuntimeError, match="no successful latest"):
        assess_publication_deployment(data, GENERATED)


def test_no_completed_publish_refuses_to_treat_http_200_as_finality():
    with pytest.raises(RuntimeError, match="no successful latest"):
        assess_publication_deployment({"data.yml": [], "ci.yml": []}, GENERATED)


def test_queued_or_waiting_publish_blocks_even_after_earlier_success():
    data = data_state(job(status="completed", conclusion="success",
                          completed="2026-11-17T05:23:24Z"), status="completed")
    data["ci.yml"] = [{
        "run": run(5, "2026-11-17T05:24:00Z", "in_progress"),
        "jobs": [job(status="queued", name="deploy")],
    }]
    with pytest.raises(RuntimeError, match="still running"):
        assess_publication_deployment(data, GENERATED)


def test_ci_checks_in_progress_without_deploy_job_is_not_final():
    data = data_state(job(status="completed", conclusion="success",
                          completed="2026-11-17T05:23:24Z"), status="completed")
    data["ci.yml"] = [{"run": run(8, "2026-11-17T05:24:00Z", "in_progress"),
                       "jobs": [{"name": "checks", "status": "in_progress"}]}]
    with pytest.raises(RuntimeError, match="active workflow may still deploy"):
        assess_publication_deployment(data, GENERATED)


def test_nonpublishing_skipped_workflow_does_not_overrule_success():
    data = data_state(job(status="completed", conclusion="success",
                          completed="2026-11-17T05:23:24Z"), status="completed")
    data["data.yml"].insert(0, {
        "run": run(6, "2026-11-17T05:28:00Z", "completed"),
        "jobs": [job(status="completed", conclusion="skipped")],
    })
    assert assess_publication_deployment(data, GENERATED)["run_id"] == 44023302604


def test_live_gate_reads_github_actions_without_paid_provider_calls():
    now = datetime(2026, 11, 18, 5, 25, tzinfo=timezone.utc)
    stamp = "2026-11-18T05:01:00Z"
    entries = {
        "actions/workflows/data.yml/runs?per_page=30": {"workflow_runs": [
            run(17, "2026-11-18T05:20:00Z", "completed")]},
        "actions/runs/17/jobs?per_page=100": {"jobs": [
            job(status="completed", conclusion="success",
                completed="2026-11-18T05:23:00Z")]},
        "actions/workflows/ci.yml/runs?per_page=30": {"workflow_runs": []},
    }
    calls = []
    def reader(path):
        calls.append(path)
        return entries[path]
    out = verify_live_publication_barrier(
        {"source_feed_generated_at": stamp},
        token="test-only", repository="BackstageTalks/tbt", now=now,
        reader=reader,
    )
    assert out["status"] == "final_deployment_verified"
    assert len(calls) == 3


def test_live_gate_refuses_unknown_credentials_and_does_not_regrade_legacy():
    now = datetime(2026, 11, 18, 5, 25, tzinfo=timezone.utc)
    with pytest.raises(RuntimeError, match="requires trusted"):
        verify_live_publication_barrier({"source_feed_generated_at": GENERATED},
                                        token="", repository="BackstageTalks/tbt", now=now)
    old = datetime(2026, 11, 17, 5, 25, tzinfo=timezone.utc)
    assert verify_live_publication_barrier({}, token=None, repository=None,
                                           now=old)["status"] == "legacy_day"


def _failed_publication_after_seal():
    failure = job(status="completed", conclusion="failure",
                  completed="2026-11-17T05:30:00Z")
    failure["steps"] = [
        {"name": name, "status": "completed", "conclusion": outcome}
        for name, outcome in [
            ("Prepare immutable serving snapshot", "failure"),
            ("Freeze immutable issuance evidence before deploy", "skipped"),
            ("Deploy refreshed feed and application", "skipped"),
            ("Confirm exactly deployed prediction publication", "skipped"),
        ]
    ]
    state = data_state(failure, status="completed", run_id=9)
    state["ci.yml"].append({
        "run": run(11, "2026-11-17T05:00:00Z", "completed"),
        "jobs": [job(status="completed", conclusion="success",
                     completed="2026-11-17T05:29:00Z", name="deploy")],
    })
    sealed = {"betting_day": "2026-11-17", "source_feed_generated_at": GENERATED,
              "generated_at": "2026-11-17T05:28:00Z", "final_offer": {"issuer_run_id": 11}}
    return state, sealed, failure


def test_readonly_preflight_failure_does_not_invalidate_sealed_offer():
    from telegram_publication_barrier import assess_final_offer_writers

    state, sealed, _ = _failed_publication_after_seal()
    assert assess_final_offer_writers(state, sealed)["status"] == "final_private_offer_writers_idle"


@pytest.mark.parametrize("unknown_or_write", [None, "success", "failure", "cancelled"])
def test_failed_publisher_with_missing_or_non_skipped_write_evidence_still_fences(unknown_or_write):
    from telegram_publication_barrier import assess_final_offer_writers

    state, sealed, failure = _failed_publication_after_seal()
    if unknown_or_write is None:
        failure["steps"].pop(1)
    else:
        failure["steps"][1]["conclusion"] = unknown_or_write
    with pytest.raises(RuntimeError, match="newer publication requires confirmation"):
        assess_final_offer_writers(state, sealed)


def test_ci_preflight_cannot_be_ignored_if_reconcile_was_run():
    from telegram_publication_barrier import assess_final_offer_writers

    state, sealed, failure = _failed_publication_after_seal()
    ci_failure = {**failure, "name": "deploy", "steps": [
        {"name": name, "status": "completed", "conclusion": outcome}
        for name, outcome in [
            ("Reconcile explicitly pinned already-issued TOP offer", "skipped"),
            ("Prepare private serving feed", "failure"),
            ("Deploy BlinQ to Azure Static Web Apps", "skipped"),
            ("Confirm deployed prediction publication", "skipped"),
        ]
    ]}
    state["ci.yml"].append({"run": run(12, "2026-11-17T05:30:00Z", "completed"),
                            "jobs": [ci_failure]})
    assert assess_final_offer_writers(state, sealed)["status"] == "final_private_offer_writers_idle"
    ci_failure["steps"][0]["conclusion"] = "success"
    with pytest.raises(RuntimeError, match="newer publication requires confirmation"):
        assess_final_offer_writers(state, sealed)
