"""Exercise the actual Match Status shell without a GitHub token or network."""
import json
import os
from pathlib import Path
import subprocess
import textwrap

import pytest

from scripts import health_morning as health


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = textwrap.dedent(
    (ROOT / ".github/workflows/match-status.yml").read_text(encoding="utf-8")
    .split("name: Dispatch daily morning health check", 1)[1]
    .split("      - name:", 1)[0].split("run: |", 1)[1]
)
STUB = r"""
date() {
  case "$2" in
    +%H) echo "$UTC_HOUR" ;;
    +%Y-%m-%d) echo 2026-12-29 ;;
    *) exit 61 ;;
  esac
}
gh() {
  case "$1 $2" in
    'api -X') echo "$PAYLOAD" ;;
    'workflow run') echo "DISPATCH $3" ;;
    *) exit 62 ;;
  esac
}
"""


def invoke(payload, hour="06", *, duplicate=False):
    encoded = json.dumps(payload)
    return subprocess.run(
        ["bash", "-c", STUB + SCRIPT], text=True, capture_output=True,
        env={"PATH": os.defpath, "PAYLOAD": encoded + ("\n" + encoded if duplicate else ""), "UTC_HOUR": hour,
             "GITHUB_REPOSITORY": "offline/example"},
    )


def previous(status="completed", conclusion="failure", attempt=1):
    return dict(status=status, conclusion=conclusion, run_attempt=attempt,
                created_at="2026-12-29T06:01:35Z")


@pytest.mark.parametrize("hour,rows,expected", [
    ("05", [], 0), ("07", [previous()], 0), ("06", [], 1),
    ("06", [previous("queued", None)], 0),
    ("06", [previous("in_progress", None)], 0),
    ("06", [previous("waiting", None)], 0),
    ("06", [previous(conclusion="success")], 0),
    ("06", [previous(conclusion="cancelled")], 0),
    ("06", [previous(conclusion="timed_out")], 1),
    ("06", [previous()], 1),
    ("06", [previous(attempt=2)], 0),
    ("06", [previous(), previous()], 0),
    ("06", [previous(), previous("queued", None)], 0),
    ("06", [previous(), previous(conclusion="success")], 0),
])
def test_dispatch(hour, rows, expected):
    run = invoke(dict(total_count=len(rows), workflow_runs=rows), hour)
    assert run.returncode == 0, run.stderr
    assert run.stdout.count("DISPATCH health-morning.yml") == expected


@pytest.mark.parametrize("payload", [
    {}, {"workflow_runs": []}, {"workflow_runs": [], "total_count": 2},
    {"workflow_runs": [None], "total_count": 1},
    {"workflow_runs": [dict(previous(), created_at="2026-12-28T06:10:00Z")], "total_count": 1},
    {"workflow_runs": [dict(previous(), created_at="2026-12-29T06:xx")], "total_count": 1},
    {"workflow_runs": [dict(previous(), created_at="2026-12-29T06:60:00Z")], "total_count": 1},
])
def test_bad_or_partial_history_stops_dispatch(payload):
    run = invoke(payload)
    assert run.returncode != 0
    assert "DISPATCH" not in run.stdout


def test_two_run_listings_cannot_trigger_a_third_dispatch():
    run = invoke(dict(total_count=2, workflow_runs=[previous(), previous()]), duplicate=True)
    assert run.returncode != 0 and "DISPATCH" not in run.stdout


@pytest.mark.parametrize("key,bad", [("offered", -1), ("started", 1.2), ("unpriced", True)])
def test_invalid_sg_diagnostic_never_enters_summary(key, bad):
    prefix = "pipeline\tstep\t2026-12-29T06:00:00Z "
    log = prefix + 'BLINQ_SG_SELECTION {"candidates":{"sets":1}}\n'
    log += prefix + 'BLINQ_SG_FREEZE ' + json.dumps({"sets": {key: bad}})
    with pytest.raises(ValueError):
        health.sg_capture_findings([log], {}, "2026-12-28")


def alarm_env(monkeypatch, tmp_path):
    for key in ("RUNNER_TEMP", "GITHUB_REPOSITORY", "GITHUB_RUN_ID"):
        monkeypatch.setenv(key, str(tmp_path))
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary"))
    monkeypatch.setattr(health, "collect", lambda now: {"Komparátor"})


def test_diagnostics_survive_github_error(monkeypatch, tmp_path):
    alarm_env(monkeypatch, tmp_path)
    summary = tmp_path / "summary"
    summary.write_text("existing\n", encoding="utf-8")

    def denied(*args):
        assert summary.read_text(encoding="utf-8").startswith("existing\n")
        assert "Komparátor" in summary.read_text(encoding="utf-8")
        raise OSError("private-error-detail")

    monkeypatch.setattr(health, "gh", denied)
    with pytest.raises(OSError):
        health.main()
    assert "private-error-detail" not in summary.read_text(encoding="utf-8")


@pytest.mark.parametrize("reply", ["", "  ", "null", "{}", "[{}]", "false", '[{"name":null}]'])
def test_unconfirmed_label_inventory_never_writes(reply, tmp_path, monkeypatch):
    alarm_env(monkeypatch, tmp_path)

    def fake(*args):
        assert args[1] == "list"
        return "[]" if args[0] == "issue" else reply

    monkeypatch.setattr(health, "gh", fake)
    with pytest.raises(ValueError):
        health.main()


@pytest.mark.parametrize("both,upcoming,alarm", [(0, 0, False), (0, 5, True), (1, 5, False), (36, 45, False)])
def test_verified_price_outage(both, upcoming, alarm, monkeypatch, capsys):
    from datetime import datetime
    monkeypatch.setattr(health, "morning_group_findings", lambda *args: set())
    monkeypatch.setattr(health, "shadow_findings", lambda *args: set())
    diag = {"brackets_readback_verified": True,
            "brackets": {"prediction_diagnostics": {"fallback_candidates": 0, "fallback_frozen": 0}}}
    coverage = dict(verified_both=both, verified_upcoming=upcoming)

    def fake(*args):
        if args[:2] == ("run", "list"):
            return json.dumps([dict(previous(conclusion="success"), databaseId=101)]) if args[3] == "match-status.yml" else "[]"
        assert args[:2] == ("run", "view")
        return "\n".join(f"{job}\tstep\t2026-12-29T06:00:00Z {json.dumps(row)}"
                          for job, row in (("match-status", diag), ("bracket-odds", coverage)))

    monkeypatch.setattr(health, "gh", fake)
    findings = health.collect(datetime.fromisoformat("2026-12-29T06:01:00+00:00"))
    assert f"{both}/{upcoming}" in capsys.readouterr().out
    assert bool(findings) == alarm
    if alarm:
        assert any("0/5" in finding for finding in findings)


def test_summary_failure_still_delivers_alarm(monkeypatch, tmp_path, capsys):
    alarm_env(monkeypatch, tmp_path)
    # A directory is not writable as a summary file, even for privileged runners.
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path))
    commands = []

    def github(*args):
        if args[:2] == ("issue", "list"):
            return json.dumps([{"number": 123, "title": health.TITLE}])
        commands.append(args)

    monkeypatch.setattr(health, "gh", github)
    health.main()
    assert [cmd[:3] for cmd in commands] == [("issue", "comment", 123)]
    assert "Komparátor" in (tmp_path / "health-alarm.md").read_text(encoding="utf-8")
    output = capsys.readouterr().out
    assert "::warning::" in output and str(tmp_path) not in output
