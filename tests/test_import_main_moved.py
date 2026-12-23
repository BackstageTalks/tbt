"""A changed import code repeats the dry-run; unrelated commits do not; a write needs a valid proof."""
import os
from pathlib import Path
import subprocess
from textwrap import dedent

import pytest

import cdb_import_code_unchanged as proof

ROOT = Path(__file__).resolve().parents[1]
MOCKS = r"""
sleep(){ :; }
sha256sum(){ echo "$SHA  x"; }
jq(){ echo 3; }
git(){ :; }
python3(){ [[ "$1 $2" == "scripts/cdb_import_code_unchanged.py abc" ]] || exit 98
  n=$(cat n); echo $((n+1)) > n; (( n >= CHANGES )); }
gh(){
  case "$1 $2" in
    "api repos/test/commits/main") echo abc ;;
    "workflow run") echo "$*" >> calls ;;
    "release download") : ;;
    "api repos/test/actions/workflows/"*) echo 123 ;;
    "api repos/test/actions/runs/123") echo "completed success" ;;
    "api repos/BackstageTalks/tbt-data/releases/tags/"*) echo '{}' ;;
    *) exit 99 ;;
  esac
}
"""


def _script(name):
    text = (ROOT / ".github/workflows" / name).read_text()
    part = 2 if name.startswith("apish") else 1
    return dedent(text.split("run: |\n", part)[part].split("      - name:", 1)[0])


@pytest.mark.parametrize("name", ["apish-cdb-import.yml", "matchstat-daily.yml"])
@pytest.mark.parametrize("changes, dry, write", [(0, 1, 1), (1, 2, 1), (3, 3, 0)])
def test_dry_run_repeats_only_for_changed_import_code(tmp_path, name, changes, dry, write):
    (tmp_path / "calls").write_text("")
    (tmp_path / "n").write_text("0")
    env = dict(os.environ, GITHUB_STEP_SUMMARY=str(tmp_path / "summary"), REPO="test", CHANGES=str(changes),
               GITHUB_RUN_ID="9", TAG="t", SHA="d" * 64, SKIP_COLLECT="true", DATA_TOKEN="x")
    done = subprocess.run(["bash", "-c", MOCKS + _script(name)], cwd=tmp_path, env=env, capture_output=True, text=True)
    calls = (tmp_path / "calls").read_text()
    assert (calls.count("matchstat_mode=dry-run"), calls.count("matchstat_mode=write")) == (dry, write), done.stderr
    assert (done.returncode == 0) is bool(write)


def test_executed_files_follow_imports_and_script_names():
    used = proof.executed_files()
    assert {"scripts/import_cdb_staged_stats.py", "scripts/cdb_matchstat_batch.py", "scripts/release_store.py",
            "scripts/cdb_global_writer_lock.py", "scripts/download_stable_cdb.py",
            "scripts/cdb_import_code_unchanged.py", "api/tbt/data/history_snapshot.py",
            "api/tbt/schemas.py"} <= used
    assert not {"scripts/pulse_results.py", "scripts/prepare_feed.py"} & used


@pytest.mark.parametrize("status, path, counts", [
    ("M", "web/index.html", False), ("A", "Claude/log/x.md", False), ("M", "tests/test_x.py", False),
    ("M", ".github/workflows/pulse-results.yml", False), ("M", "scripts/pulse_results.py", False),
    ("M", "api/tbt/assets/blinq_logo_email.png", False),
    ("M", "scripts/import_cdb_staged_stats.py", True), ("M", "api/tbt/data/history_snapshot.py", True),
    ("M", proof.WORKFLOW, True), ("M", ".github/cdb-staged-stats-request.json", True),
    ("M", "api/requirements-train.txt", True), ("A", "scripts/json.py", True), ("D", "api/tbt/new.py", True),
    ("M", "pytest.ini", True)])
def test_only_provably_unrelated_changes_are_ignored(status, path, counts):
    assert bool(proof.relevant([(status, path)], proof.executed_files())) is counts


def test_unknown_commit_is_never_a_proof():
    for argument in (["bad"], ["f" * 40], []):
        done = subprocess.run(["python3", "scripts/cdb_import_code_unchanged.py", *argument], cwd=ROOT, capture_output=True)
        assert done.returncode == 1
