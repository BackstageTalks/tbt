"""Offline Raptor and API.SH workflow contracts. No GitHub or provider requests."""
import pytest
import json
import os
from pathlib import Path
import subprocess
from textwrap import dedent

ROOT = Path(__file__).resolve().parents[1] / ".github/workflows"
NIGHT = (ROOT / "tennis-nightly.yml").read_text()
IMPORT = (ROOT / "raptor-cdb-import.yml").read_text()
WRITER = (ROOT / "cdb-staged-stats-import.yml").read_text()


def test_only_real_history_collection_enables_import():
    query = NIGHT.split("ready=\"$(jq -r '", 1)[1].split("' .cache/", 1)[0]
    for account, outcome, calls, expected in [
        ("raptor:main", "data", 1, "true"), ("raptor:B", "no_new_data", 3, "true"),
        ("raptor:B", "no_new_data", 0, "true"), ("raptor:main", "failure", 1, "false"), ("raptor:main", "data", 0, "false"),
        ("ash:main", "data", 3, "false"), ("raptor:BT", "data", 3, "false"),
    ]:
        report = {"status": "ok", "accounts": {account: {"calls": calls, "outcome": outcome}}}
        assert subprocess.check_output(["jq", "-r", query], input=json.dumps(report), text=True).strip() == expected
    assert "needs.collect.outputs.raptor_ready == 'true'" in NIGHT
    assert "!cancelled() && inputs.check_only != true" in NIGHT
    assert NIGHT.index("raptor_ready=$ready") < NIGHT.index("Check TDA independently")
    assert "uses: ./.github/workflows/raptor-cdb-import.yml" in NIGHT


@pytest.mark.parametrize("provider", ["raptor", "apish"])
def test_empty_batch_never_releases_or_dispatches(tmp_path, provider):
    workflow = (ROOT / f"{provider}-cdb-import.yml").read_text()
    build = dedent(workflow.split("run: |\n", 1)[1].split("      - name:", 1)[0])
    env = dict(os.environ, GITHUB_STEP_SUMMARY=str(tmp_path / "summary"), DATA_REPO="private",
               GITHUB_ENV=str(tmp_path / "env"), GITHUB_RUN_ID="11", GITHUB_RUN_ATTEMPT="1", COLLECTION_RUN="")
    subprocess.run(["bash", "-c", "gh(){ exit 99; }; python(){ :; };\n" + build],
                   cwd=tmp_path, env=env, check=True)
    assert "nothing new" in (tmp_path / "summary").read_text()
    assert not (tmp_path / "env").exists()
    assert "if: env.TAG != ''" in workflow


def test_raptor_uses_existing_guarded_writer():
    assert "workflow_call:" in IMPORT and "workflow_dispatch:" in IMPORT
    assert "blinq-matchstat-raptor-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT" in IMPORT
    assert "python scripts/raptor_cdb_batch.py" in IMPORT
    assert IMPORT.index("matchstat_mode=dry-run") < IMPORT.index('matchstat_dry_run="$dry_id"')
    assert "import_cdb_staged_stats.py" not in IMPORT
    assert '[[ "$conclusion" == success ]]' in IMPORT
    assert '[[ "$MATCHSTAT_TAG" =~ ^blinq-matchstat-' in WRITER
    for guard in ("cdb_global_writer_lock.py acquire", "backup-readback", "persisted-readback", "idempotence"):
        assert guard in WRITER


@pytest.mark.parametrize("provider", ["raptor", "apish"])
def test_failed_dry_run_blocks_write_and_success_binds_run_id(tmp_path, provider):
    workflow = (ROOT / f"{provider}-cdb-import.yml").read_text()
    dispatch = dedent(workflow.split("run: |\n", 2)[2].split("      - name:", 1)[0])
    mocks = r"""
sleep(){ :; }
gh(){
  case "$1 $2" in
    "api repos/test/commits/main") echo abc ;;
    "workflow run") echo "$*" >> calls ;;
    "api repos/test/actions/workflows/"*) echo 123 ;;
    "api repos/test/actions/runs/123") echo "completed $RESULT" ;;
    *) exit 99 ;;
  esac
}
"""
    for result in ("failure", "success"):
        env = dict(os.environ, GITHUB_STEP_SUMMARY=str(tmp_path / "summary"), REPO="test",
                   GITHUB_SHA="abc", TAG="test", SHA="d" * 64, RESULT=result)
        (tmp_path / "calls").write_text("")
        proc = subprocess.run(["bash", "-c", mocks + dispatch], cwd=tmp_path, env=env)
        calls = (tmp_path / "calls").read_text().splitlines()
        assert "matchstat_mode=dry-run" in calls[0]
        if result == "failure":
            assert proc.returncode != 0 and len(calls) == 1
        else:
            assert proc.returncode == 0 and len(calls) == 2
            assert "matchstat_mode=write -f matchstat_dry_run=123" in calls[1]
