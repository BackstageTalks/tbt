"""Offline synthetic coverage of daily C-031 scorecard projection."""
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys

import pytest
import yaml

from scripts import blinq_daily_scorecard as d
from scripts import blinq_scorecard as s

NOW = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
DAY = NOW.date()


def row(i, age, correct, price=2., section="top_daily", status=None):
    day = DAY - timedelta(days=age)
    issue = datetime.combine(day, datetime.min.time(), timezone.utc)
    result = {"status": status or ("hit" if correct else "miss"),
              "correct": correct, "settled_at": (issue + timedelta(hours=5)).isoformat()}
    return {"event_id": f"synthetic-{i}", "match_id": f"synthetic-{i}",
            "market_publications": [{
                "publication_status": "published", "section": section,
                "market": "match_winner", "selection_id": "synthetic-player",
                "betting_day": day.isoformat(), "issued_at": issue.isoformat(),
                "odds": price, "result": result,
            }]}


def artifacts(rows):
    return {k: (rows if k == "ledger" else None, {"producer": p},
                None if k == "ledger" else "artifact not supplied")
            for k, p in s.PRODUCERS.items()}


def build(rows):
    return d.build_daily(artifacts(rows), NOW, DAY)


def test_windows_roi_wilson_categories_and_void():
    rows = [row(1, 0, True), row(2, 6, False), row(3, 7, True, 1.5),
            row(4, 30, False), row(5, 0, None, status="void"),
            row(6, 0, None, status="void_unresolved"), row(7, 0, True, 1.8, "value"),
            row(8, 0, True, 1.5, "prime")]
    r = build(rows + [deepcopy(rows[0])])
    a = r["performance"]["TOP"]
    assert a["7d"]["n"] == 2 and a["7d"]["hit_rate"] == .5
    assert a["7d"]["wilson95"] == pytest.approx(s.wilson(1, 2))
    assert a["7d"]["roi"] == 0.
    assert a["7d"]["void"] == 2
    assert a["30d"]["n"] == 3 and a["30d"]["roi"] == pytest.approx(.5 / 3)
    assert a["all"]["n"] == 4 and a["all"]["roi"] == pytest.approx(-.5 / 4)
    assert r["performance"]["VALUE"]["7d"]["roi"] == pytest.approx(.8)
    assert r["performance"]["LOCKS"]["7d"]["roi"] == pytest.approx(.5)
    assert len(r["criteria"]) == 14
    assert "| TOP | 7d | 2 | 50.00% |" in d.markdown(r)
    assert "synthetic-" not in json.dumps(r)


def test_conflict_invalid_missing_price_future_and_empty():
    valid = row(1, 0, True)
    conflict = deepcopy(valid)
    conflict["market_publications"][0]["odds"] = 1.5
    r = build([valid, conflict])["performance"]["TOP"]["7d"]
    assert r["status"] == "NOT_MEASURED" and r["hit_rate"] is None
    r = build([row(2, 0, True, None)])["performance"]["TOP"]["7d"]
    assert r["hit_rate"] == 1 and r["roi"] is None and r["roi_priced_n"] == 0
    future = row(3, 0, True)
    future["market_publications"][0]["result"]["settled_at"] = (NOW + timedelta(hours=1)).isoformat()
    r = build([future])["performance"]["TOP"]["7d"]
    assert r["n"] == 0 and r["hit_rate"] is None and r["wilson95"] is None
    assert build([])["performance"]["LOCKS"]["all"]["status"] == "INSUFFICIENT_SAMPLE"


def test_manifest_bound_cli_and_summary(tmp_path):
    ledger = tmp_path / "ledger.json"
    manifest = tmp_path / "_tbt_bundle_manifest.json"
    out = tmp_path / "out"
    summary = tmp_path / "summary.md"
    raw = json.dumps([row(1, 0, True)]).encode()
    ledger.write_bytes(raw)
    manifest.write_text(json.dumps({"files": {"ledger.json": {
        "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}}}))
    args = ["--ledger", str(ledger), "--manifest", str(manifest), "--as-of", NOW.isoformat(),
            "--out-dir", str(out), "--summary", str(summary)]
    assert d.main(args) == 0
    report = json.loads((out / f"scorecard-{DAY.isoformat()}.json").read_text())
    assert report["performance"]["TOP"]["7d"]["n"] == 1
    assert "synthetic-" not in summary.read_text()
    ledger.write_text("[]")
    with pytest.raises(SystemExit) as exc:
        d.main(args)
    assert exc.value.code == 2


def test_workflow_scorecard_after_settlement_pipeline():
    workflow = (Path(__file__).resolve().parents[1] / ".github/workflows/data.yml").read_text()
    assert workflow.index("id: execute_operation") < workflow.index("id: daily_scorecard")
    assert workflow.index("id: daily_scorecard") < workflow.index("- name: Warn if daily scorecard unavailable")
    assert "steps.daily_scorecard.outcome == 'failure'" in workflow
    assert "scripts.blinq_daily_scorecard" in workflow
    start = workflow.index("id: daily_scorecard")
    end = workflow.index("- name: Warn if daily scorecard unavailable")
    warning_end = workflow.index("\n      - name: ", end + 1)
    group = workflow[start:warning_end]
    assert group.count("continue-on-error: true") == 1
    assert "continue-on-error: true" in workflow[start:end]
    assert "continue-on-error" not in workflow[end:warning_end]
    assert "daily_scorecard_upload" not in workflow and "blinq-daily-scorecard" not in workflow
    assert 'mktemp -d "$RUNNER_TEMP/blinq-scorecard.XXXXXX"' in group
    assert 'trap \'rm -rf -- "$scorecard_dir"\' EXIT' in group
    assert '--summary "$scorecard_dir/scorecard.md" >/dev/null 2>&1' in group
    assert '--summary "$GITHUB_STEP_SUMMARY"' not in group
    assert group.count('>> "$GITHUB_STEP_SUMMARY"') == 2
    assert "optional_blend_monitor" not in workflow
    assert workflow.count("id: daily_blend_monitor\n") == 1
    assert workflow.count("id: daily_blend_monitor_upload\n") == 1


def test_unscoped_invalid_entries_reported_once_and_scoped_invalid_only_in_window():
    bad_day = row(2, 0, True)
    bad_day["market_publications"][0]["betting_day"] = "invalid"
    bad_section = row(3, 0, True)
    del bad_section["market_publications"][0]["section"]
    old_bad = row(4, 20, True)
    del old_bad["market_publications"][0]["selection_id"]
    result = build([row(1, 0, True), {"market_publications": "invalid"},
                    {"market_publications": [None]}, bad_day, bad_section, old_bad])
    top = result["performance"]["TOP"]
    assert top["7d"]["status"] == "MEASURED" and top["7d"]["n"] == 1
    assert top["7d"]["invalid"] == 0
    assert top["30d"]["invalid"] == 0 and top["all"]["invalid"] == 0
    assert top["30d"]["status"] == "NOT_MEASURED" and top["all"]["status"] == "NOT_MEASURED"
    assert result["performance"]["VALUE"]["all"]["invalid"] == 0
    assert result["data_quality"] == {
        "unscoped_invalid": 4,
        "unscoped_invalid_by_reason": {
            "malformed_publication": 1, "malformed_publications_list": 1,
            "missing_category_or_betting_day": 2,
        },
        "scoped_invalid": 1,
        "scoped_invalid_by_category": {"TOP": 1},
    }
    assert "Unscoped invalid ledger entries (reported once): 4" in d.markdown(result)
    assert "blend_monitor" not in result



def test_manifest_bound_cli_reports_invalid_ledger_record_once(tmp_path):
    ledger = tmp_path / "ledger.json"
    manifest = tmp_path / "_tbt_bundle_manifest.json"
    out = tmp_path / "out"
    summary = tmp_path / "summary.md"
    raw = json.dumps([row(1, 0, True), "synthetic-private-damage", None]).encode()
    ledger.write_bytes(raw)
    manifest.write_text(json.dumps({"files": {"ledger.json": {
        "sha256": hashlib.sha256(raw).hexdigest(), "bytes": len(raw)}}}))
    assert s.load_artifacts({"ledger": ledger, "manifest": manifest})["ledger"][0] is None
    assert d.main(["--ledger", str(ledger), "--manifest", str(manifest),
                   "--as-of", NOW.isoformat(), "--out-dir", str(out), "--summary", str(summary)]) == 0
    report_text = (out / f"scorecard-{DAY.isoformat()}.json").read_text()
    report = json.loads(report_text)
    assert report["data_quality"]["unscoped_invalid"] == 2
    assert report["data_quality"]["unscoped_invalid_by_reason"] == {"malformed_ledger_row": 2}
    assert [report["performance"]["TOP"][w]["n"] for w in d.WINDOWS] == [1, 1, 1]
    assert [report["performance"]["TOP"][w]["invalid"] for w in d.WINDOWS] == [0, 0, 0]
    assert report["criteria"][5] == {"id": 6, "status": "NOT_MEASURED"}
    assert "synthetic-" not in summary.read_text() + report_text


def test_unrecognized_category_in_diagnostics_never_exports_raw_label():
    malformed = row(1, 0, True, section="synthetic-private-damage")
    del malformed["market_publications"][0]["selection_id"]
    result = build([malformed])
    assert result["data_quality"]["scoped_invalid_by_category"] == {"OTHER": 1}
    assert "synthetic-private-damage" not in json.dumps(result) + d.markdown(result)



@pytest.mark.parametrize("valid_manifest", [True, False])
def test_actual_workflow_step_emits_generic_summary_and_removes_private_files(tmp_path, valid_manifest):
    root = Path(__file__).resolve().parents[1]
    workflow = yaml.safe_load((root / ".github/workflows/data.yml").read_text())
    steps = workflow["jobs"]["pipeline"]["steps"]
    step = next(s for s in steps if s.get("id") == "daily_scorecard")
    warning = next(s for s in steps if s.get("name") == "Warn if daily scorecard unavailable")
    local = tmp_path / ".cache/tbt/predictions"
    local.mkdir(parents=True)
    raw = json.dumps([row(1, 0, True), "synthetic-private-damage"]).encode()
    (local / "ledger.json").write_bytes(raw)
    (local / "_tbt_bundle_manifest.json").write_text(json.dumps({"files": {"ledger.json": {
        "sha256": hashlib.sha256(raw if valid_manifest else b"other").hexdigest(), "bytes": len(raw)}}}))
    runner_temp = tmp_path / "runner"
    runner_temp.mkdir()
    summary = tmp_path / "summary.md"
    summary.touch()
    env = {**os.environ, "RUNNER_TEMP": str(runner_temp), "GITHUB_STEP_SUMMARY": str(summary),
           "PYTHONPATH": str(root), "PATH": str(Path(sys.executable).parent) + os.pathsep + os.environ["PATH"]}
    completed = subprocess.run(["bash", "-c", step["run"]], cwd=tmp_path, env=env,
                               capture_output=True, text=True, check=False)
    assert list(runner_temp.iterdir()) == []
    combined = completed.stdout + completed.stderr
    if valid_manifest:
        assert completed.returncode == 0
        assert summary.read_text() == "Daily scorecard computed; no data exported.\n"
    else:
        assert completed.returncode != 0
        warning_run = subprocess.run(["bash", "-c", warning["run"]], cwd=tmp_path, env=env,
                                     capture_output=True, text=True, check=True)
        combined += warning_run.stdout + warning_run.stderr
        assert summary.read_text() == "Daily scorecard unavailable.\n"
    assert "synthetic-" not in combined + summary.read_text()
    assert "hit_rate" not in combined + summary.read_text()
