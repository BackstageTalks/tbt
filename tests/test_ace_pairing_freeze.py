"""Private archive scope, clock and source binding, no live request."""
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
import json
import subprocess

import pytest

import ace_pairing_freeze as freeze
from archive_fortuna_aces import ArchiveError
from fortuna_aces_capture import INDEX, collect
from test_archive_fortuna_aces import FakeGitHub
from test_fortuna_aces_quotes import DAY, URL, CAPTURE, card, html


def capture():
    now = datetime.fromisoformat("2026-11-30T04:30:00+00:00")
    row = {**card(), "internal_secret": "not-copied", "betting": {"odds": 99}}
    return freeze.planned_snapshot([row], day=DAY, observed_at=now)


def test_prematch_freeze_is_a_separate_minimal_local_identity(tmp_path):
    planned = capture()
    assert planned["as_of"] == "2026-11-30T04:30:00+00:00"
    assert planned["planned"][0]["selection_id"] == card()["selection_id"]
    assert "not-copied" not in repr(planned) and "betting" not in planned["planned"][0]
    p = tmp_path / "planned.json"
    freeze.local_write(p, planned)
    assert p.stat().st_mode & 0o777 == 0o600
    with pytest.raises(FileExistsError):
        freeze.local_write(p, {})
    assert json.loads(p.read_bytes()) == planned
    with pytest.raises(ArchiveError):
        freeze.planned_snapshot([{**card(), "issued_at": "frozen"}], day=DAY,
                               observed_at=planned["as_of"])
    with pytest.raises(ArchiveError):
        freeze.planned_snapshot([card()], day=DAY, observed_at="2026-11-29T04:30:00+00:00")


def test_only_independently_verified_private_repo_and_exact_readback():
    path = f"{freeze.PREFIX}/{DAY}/planned-100-1.json"
    fake = FakeGitHub(path=path, write_error=subprocess.TimeoutExpired("gh", 8))

    def router(args, *, is_private=True):
        if args == ["gh", "api", f"repos/{freeze.DATA_REPO}"]:
            return json.dumps({"full_name": freeze.DATA_REPO, "private": is_private}).encode()
        return fake(args)

    for repo in ("BackstageTalks/tbt", "elsewhere/tbt-data"):
        with pytest.raises(ArchiveError):
            freeze.persist(capture(), run_id=100, attempt=1, repo=repo, runner=router)
    with pytest.raises(ArchiveError):
        freeze.persist(capture(), run_id=100, attempt=1,
                       runner=lambda args: router(args, is_private=False))
    assert fake.calls == []
    receipt = freeze.persist(capture(), run_id=100, attempt=1, runner=router)
    assert receipt["status"] == "PRIVATE_READBACK_VERIFIED"
    assert fake.saved == freeze.encode(capture())
    assert len(fake.puts) == 1 and "sha" not in fake.puts[0]
    freeze.persist(capture(), run_id=100, attempt=1, runner=router)
    assert len(fake.puts) == 1
    with pytest.raises(ArchiveError):
        freeze.persist({**capture(), "planned": []}, run_id=100, attempt=1, runner=router)
    assert len(fake.puts) == 1


def test_private_fortuna_inventory_records_actual_opened_not_just_selected(tmp_path):
    other = URL.replace("zverev-shelton", "unopened")
    scan, fetched = {}, []

    def get(url):
        fetched.append(url)
        return f'<a href="{URL}"></a><a href="{other}"></a>' if url == INDEX else html()

    report = collect(date.fromisoformat(DAY), get=get, now=CAPTURE, max_events=1,
                     sleep_seconds=0, private_scan=scan)
    assert fetched == [INDEX, URL]
    assert scan["urls"] == [URL, other] and scan["scanned_urls"] == [URL]
    assert [b["source_url"] for b in scan["bindings"]] == [URL]
    assert "scanned_urls" not in report and "bindings" not in report
    path = tmp_path / "odds.json"
    path.write_bytes(freeze.encode(report))
    bound = freeze.bind_fortuna_report(scan, path)
    assert len(bound["source_report_sha256"]) == 64
    with pytest.raises(ArchiveError):
        freeze.bind_fortuna_report({**scan, "opened_count": 0}, path)


def test_workflow_private_snapshots_are_not_actions_artifacts():
    import yaml

    root = Path(__file__).resolve().parents[1]
    stage = ".github/workflows/"
    for name in ("fortuna-aces.yml", "data.yml"):
        jobs = yaml.safe_load((root / (stage + name)).read_text())["jobs"]
        steps = [s for j in jobs.values() for s in j.get("steps", [])]
        writes = [s for s in steps if "ace_pairing_freeze.py" in s.get("run", "")]
        assert len(writes) == 1 and writes[0]["continue-on-error"]
        artifact_paths = [s.get("with", {}).get("path", "") for s in steps
                          if "upload-artifact" in s.get("uses", "")]
        assert all("ace-planned" not in p and "ace-scan" not in p and "RUNNER_TEMP" not in p
                   for p in artifact_paths)
