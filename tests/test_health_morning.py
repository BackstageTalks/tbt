import json
import pytest
from scripts import health_morning as health


@pytest.mark.parametrize("errors,opened,expected", [
    (set(), [], []),
    ({"Komparátor"}, [], ["create"]),
    ({"Admin prepínače"}, [{"number": 123, "title": health.TITLE}], ["comment"]),
])
def test_one_alarm(errors, opened, expected, tmp_path, monkeypatch):
    commands = []
    def gh(*args):
        if args[:2] == ("label", "list"):
            return "[]"
        if args[:2] == ("issue", "list"):
            return json.dumps(opened)
        if args[0] == "issue":
            commands.append(args[1])
    monkeypatch.setattr(health, "collect", lambda now: errors)
    monkeypatch.setattr(health, "gh", gh)
    for key in ("RUNNER_TEMP", "GITHUB_REPOSITORY", "GITHUB_RUN_ID"):
        monkeypatch.setenv(key, str(tmp_path))
    health.main()
    assert commands == expected


@pytest.mark.parametrize("marker", ["Admin offer flags unavailable", "Admin offer flags stale",
                                    "COMPARATOR_DEGRADED", "no_verified_comparator"])
def test_old_and_new_warnings(marker):
    messages = "pipeline\tstep\t2026-12-10T03:00:00Z ##[warning]" + marker
    expected = "Admin prepínače" if marker.startswith("Admin") else "Komparátor"
    assert expected in health.morning_findings(messages, [], "2026-12-10")


@pytest.mark.parametrize("diag,expected", [
    ({"fallback_candidates": 5}, False),
    ({"inference_errors": {"ComparatorIndexError:comparator index / directory mismatch": 1}}, True),
    ({"budget_stop_reason": "index_unavailable"}, True),
    ({"inference_errors": {"ComparatorIndexError:player_not_found": 1}}, False),
])
def test_match_status_comparator_compatibility(diag, expected):
    assert health.comparator_unavailable(diag) is expected


def _run_line(message, job="pipeline"):
    return f"{job}\tstep\t2026-12-10T03:00:00Z {message}"


def test_prepared_target_is_not_served_day():
    day = "2026-12-21"
    data = dict(target_offer_day=day, betting_day="2026-12-20", status="verified",
                stale=False, visible_counts={"top_daily_picks": 1})
    def findings():
        line = _run_line("BLINQ_SERVING_READBACK " + json.dumps(data), "deploy")
        return health.morning_findings(line, [], day)
    assert any("Chýba potvrdenie" in e for e in findings())
    data.update(betting_day=day, visible_counts=dict(top_daily_picks=0, value_picks=0, prime_picks=3))
    assert any("TOP 0 a VALUE 0" in e for e in findings())


def test_recovery_readback_uses_same_parent_and_keeps_refresh_diagnostics():
    runs = [
        {"databaseId": 2, "displayTitle": "BlinQ morning refresh 10", "status": "completed"},
        {"databaseId": 1, "displayTitle": "BlinQ morning refresh 10", "status": "completed"},
        {"databaseId": 0, "displayTitle": "BlinQ morning refresh 9", "status": "completed"},
    ]
    offer = {"betting_day": "2026-12-10", "target_offer_day": "2026-12-10", "status": "verified",
             "stale": False, "visible_counts": {"top_daily_picks": 4}}
    logs = {
        1: "\n".join([_run_line("  MODE: refresh"),
                      _run_line(json.dumps({"warning": "morning_memory_budget", "skipped": "point_handoff"})),
                      _run_line("##[warning]Admin offer flags stale")]),
        2: "\n".join([_run_line("  MODE: deploy-current"),
                      _run_line("BLINQ_SERVING_READBACK " + json.dumps(offer), "deploy")]),
    }

    def get_jobs(rid):
        return [{"name": "Post-deploy point model and SG shadow", "conclusion": "success"}] if rid == 2 else []

    errors = health.morning_group_findings(runs, logs.__getitem__, get_jobs, "2026-12-10")
    assert errors == {"point_handoff preskočený", "Admin prepínače"}


def test_missing_and_invalid_match_status_are_distinct():
    assert health.match_status_report("") == (None, None, False)
    invalid = _run_line('{"brackets_readback_verified":true,"brackets":{}}', "match-status")
    assert health.match_status_report(invalid) == (None, None, True)
    row = {"brackets_readback_verified": True,
           "brackets": {"prediction_diagnostics": {"fallback_candidates": 5, "fallback_frozen": 2}}}
    coverage = {"verified_both": 4, "verified_upcoming": 5}
    log = "\n".join([_run_line(json.dumps(row), "match-status"),
                     _run_line(json.dumps(coverage), "bracket-odds")])
    assert health.match_status_report(log) == (row["brackets"]["prediction_diagnostics"], (4, 5), False)


def test_health_schedule_is_external_and_storage_fallback_is_configured():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1]
    health_yml = (root / ".github/workflows/health-morning.yml").read_text(encoding="utf-8")
    match_yml = (root / ".github/workflows/match-status.yml").read_text(encoding="utf-8")
    assert "  schedule:" not in health_yml
    assert "workflow_dispatch:" in health_yml
    assert "github.ref == 'refs/heads/main'" in health_yml
    assert 'secrets.BLINQ_MEDIA_STORAGE_CONNECTION_STRING || secrets.BLINQ_STORAGE_CONNECTION_STRING' in health_yml
    assert 'python -m pip install -r api/requirements.txt' not in health_yml
    assert 'api/requirements-runtime.lock azure-storage-blob' in health_yml
    assert 'continue-on-error: true' in health_yml
    assert "azure-storage-blob" in (root / "api/requirements.txt").read_text(encoding="utf-8")
    dispatch = match_yml.split("name: Dispatch daily morning health check", 1)[1].split("      - name:", 1)[0]
    assert 'date -u +%H' in dispatch and '!= "06"' in dispatch
    assert "gh workflow run health-morning.yml" in dispatch
    assert "event=workflow_dispatch -f branch=main" in dispatch
    assert "already dispatched today" in dispatch


def test_zero_alert_requires_complete_current_evidence_and_respects_recovery():
    day = "2026-12-12"
    jobs = [{"name": "Post-deploy point model and SG shadow", "conclusion": "success"}]
    keys = ("top_daily_picks", "prime_picks", "value_picks", "ace_picks", "sg_picks", "doubles_picks")
    counts = dict.fromkeys(keys, 0)
    counts.update(upcoming=25, results=100)

    def report(values, stale=False):
        return _run_line("BLINQ_SERVING_READBACK " + json.dumps(dict(
            target_offer_day=day, betting_day=day, status="verified", stale=stale, visible_counts=values)), "deploy")

    empty = report(counts)
    live = report(dict(counts, top_daily_picks=1))
    assert any("0 tipov" in e for e in health.morning_findings(empty, jobs, day))
    for msg in (report(counts, True), report({}), report(dict(counts, sg_picks=False)),
                report(dict(counts, ace_picks=1))):
        assert not any("0 tipov" in e for e in health.morning_findings(msg, jobs, day))
    assert not health.morning_findings(empty + "\n" + live, jobs, day)
    assert any("0 tipov" in e for e in health.morning_findings(live + "\n" + empty, jobs, day))


@pytest.mark.parametrize("response,create_label", [
    ("", True), ("  \n", True), ("[]", True),
    ('[{"name":"other-alarm"}]', True), ('[{"name":"alarm"}]', False),
])
def test_first_alarm_without_existing_issue(response, create_label, tmp_path, monkeypatch):
    writes = []

    def fake_gh(*args):
        if args[:2] == ("issue", "list"):
            return "[]"
        if args[:2] == ("label", "list"):
            return response
        writes.append(args)

    monkeypatch.setattr(health, "collect", lambda now: {"Komparátor"})
    monkeypatch.setattr(health, "gh", fake_gh)
    monkeypatch.setenv("RUNNER_TEMP", str(tmp_path))
    monkeypatch.setenv("GITHUB_REPOSITORY", "BackstageTalks/tbt")
    monkeypatch.setenv("GITHUB_RUN_ID", "49074504716")
    health.main()
    assert [cmd[:2] for cmd in writes] == ([("label", "create")] if create_label else []) + [("issue", "create")]
    if create_label:
        assert writes[0][2] == "alarm"
    assert writes[-1][2:6] == ("--title", health.TITLE, "--label", "alarm")
    assert "Komparátor" in (tmp_path / "health-alarm.md").read_text(encoding="utf-8")


def test_invalid_label_response_does_not_trigger_writes(tmp_path, monkeypatch):
    def fake_gh(*args):
        assert args[1] == "list"
        return "[]" if args[0] == "issue" else "not JSON"

    monkeypatch.setattr(health, "collect", lambda now: {"Komparátor"})
    monkeypatch.setattr(health, "gh", fake_gh)
    for name in ("RUNNER_TEMP", "GITHUB_REPOSITORY", "GITHUB_RUN_ID"):
        monkeypatch.setenv(name, str(tmp_path))
    with pytest.raises(json.JSONDecodeError):
        health.main()


def test_sg_readback_counts_market_clocks_not_base_cards(monkeypatch, capsys):
    from datetime import datetime
    now = datetime.fromisoformat("2026-12-21T06:00:00+00:00")
    card = {"frozen_at": "2026-12-19T10:00:00Z", "scheduled_at": "2026-12-20T14:00:00Z",
            "sg_shadow": {"sets": {"market": "sets", "frozen_at": "2026-12-19T23:10:00Z"},
                          "games": {"market": "games", "frozen_at": "2026-12-20T14:00:00Z"}}}
    cards = {"private": card, "basic": {"frozen_at": "2026-12-20T11:00:00Z"}}
    monkeypatch.setattr(health, "_url", lambda kind: "private")
    monkeypatch.setattr(health, "read_blob", lambda url: (cards, "etag"))
    assert not health.shadow_findings(now)
    output = capsys.readouterr().out
    assert "private" not in output
    daily = json.loads(output.removeprefix("BLINQ_SG_READBACK "))["daily"]
    assert daily["2026-12-20"] == {"sets": 1, "games": 0}
    assert daily["2026-12-19"] == {"sets": 0, "games": 0}
    assert len(daily) == 7 and "2026-12-21" not in daily


def test_sg_readback_distinguishes_unavailable_and_zero(monkeypatch, capsys):
    from datetime import datetime
    now = datetime.fromisoformat("2026-12-21T06:00:00+00:00")
    monkeypatch.setattr(health, "_url", lambda kind: "private")
    for result in [({}, None), ({"x": {"sg_shadow": {"sets": {}}}}, "etag")]:
        monkeypatch.setattr(health, "read_blob", lambda url: result)
        assert health.shadow_findings(now) == {"SG shadow sa nepodarilo načítať"}
        assert capsys.readouterr().out.strip() == 'BLINQ_SG_READBACK {"status":"unavailable"}'
    monkeypatch.setattr(health, "read_blob", lambda url: ({}, "etag"))
    assert health.shadow_findings(now)
    assert '"sets": 0, "games": 0' in capsys.readouterr().out


def _sg_log(candidates, freeze=None, failure=None):
    rows = ["BLINQ_SG_SELECTION " + json.dumps({"candidates": candidates})]
    if failure:
        rows.append(json.dumps({"BLINQ_SG_HANDOFF": {"phase": "candidate", "reason": failure},
                                "warning": "point_model_shadow_failed"}))
    if freeze:
        rows.append("BLINQ_SG_FREEZE " + json.dumps({"sets": freeze, "games": {"offered": 0}}))
    return "\n".join(f"pipeline\tstep\t2026-12-20T09:00:00.0Z {row}" for row in rows)


def test_sg_alarm_only_when_candidates_were_lost():
    def check(*logs, stored=0):
        return health.sg_capture_findings(logs, {"sets": stored, "games": 0}, "2026-12-20")
    some, none = {"sets": 3, "games": 0}, {"sets": 0, "games": 0}
    assert not check(_sg_log(none))  # only ITF, or nothing on the board
    assert not check(_sg_log(none, failure="MissingCandidatePredictions"))
    assert not check(_sg_log(some, {"offered": 3, "unpriced": 3}))  # nobody listed a price
    assert not check(_sg_log(some, {"offered": 3, "unpriced": 1, "started": 2}))
    assert not check(_sg_log(some, {"offered": 3, "contract_rejected": 2, "prepared": 1}), stored=1)
    rejected, = check(_sg_log(some, {"offered": 3, "unpriced": 1, "contract_rejected": 2}))
    assert "SETY" in rejected and "kandidátov 3" in rejected
    lost, = check(_sg_log(some, {"offered": 2, "prepared": 2}))  # prepared, but storage kept nothing
    assert "uložených 0" in lost
    failed, = check(_sg_log(some, failure="MissingCandidatePredictions"))
    assert "MissingCandidatePredictions" in failed
    assert "nespustilo" in next(iter(check(_sg_log(some))))
    late = _sg_log(some) + '\npipeline\tstep\t2026-12-20T14:00:00.0Z {"BLINQ_SG_HANDOFF": {"phase": "daytime", "reason": "outside_window"}}'
    assert not check(_sg_log(none), late)
    assert check("") == {"SG meranie 2026-12-20: chýbajú počty výberu"}


def test_sg_alarm_reads_the_last_completed_day(monkeypatch):
    from datetime import datetime
    now = datetime.fromisoformat("2026-12-21T06:00:00+00:00")
    cards = {"x": {"frozen_at": "2026-12-20T11:00:00Z", "scheduled_at": "2026-12-20T14:00:00Z"}}
    monkeypatch.setattr(health, "_url", lambda kind: "private")
    monkeypatch.setattr(health, "read_blob", lambda url: (cards, "etag"))
    days = []
    def logs(day):
        days.append(day)
        yield _sg_log({"sets": 1, "games": 0}, failure="MissingCandidatePredictions")
    assert len(health.shadow_findings(now, logs)) == 1 and days == ["2026-12-20"]
    def broken(day):
        raise OSError
    assert health.shadow_findings(now, broken) == {"SG meranie 2026-12-20: nedostupné podklady"}
