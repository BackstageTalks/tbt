"""Both collectors must invoke the same guarded archive-only import."""
import json
import os
from pathlib import Path
import subprocess
from textwrap import dedent

import pytest

ROOT = Path(__file__).resolve().parents[1] / ".github/workflows"
IMPORT = (ROOT / "apish-cdb-import.yml").read_text()


@pytest.mark.parametrize("workflow", ["tennis-nightly", "tennis-manual"])
def test_history_gate(workflow):
    text = (ROOT / (workflow + ".yml")).read_text()
    query = text.split("ash=\"$(jq -er '", 1)[1].split("' .cache/", 1)[0]
    for account, outcome, expected in [
        ("ash:main", "data", "true"), ("ash:B", "data", "true"),
        ("ash:main", "no_new_data", "true"), ("ash:main", "failure", "false"),
        ("ash:B", "cooldown", "false"), ("ash:BT", "data", "false"),
        ("raptor:main", "data", "false"),
    ]:
        report = {"status": "ok", "accounts": {account: {"calls": 1, "outcome": outcome}}}
        assert subprocess.check_output(["jq", "-er", query], input=json.dumps(report), text=True).strip() == expected
    for report in ({"check": "ok"}, {"status": "already_claimed"}, {"status": "already_claimed_or_blocked"}):
        assert subprocess.check_output(["jq", "-er", query], input=json.dumps(report), text=True).strip() == "false"
    job = text.split("  apish-import:", 1)[1]
    assert "!cancelled() && inputs.check_only == false" in job
    assert "needs.collect.outputs.apish_ready == 'true'" in job
    assert "uses: ./.github/workflows/apish-cdb-import.yml" in job
    assert "needs: collect" in job
    assert "RAPIDAPI_KEY" not in text and "raptor-" not in text


def test_guarded_archive_import():
    assert "workflow_call:" in IMPORT and "workflow_dispatch:" in IMPORT
    assert "blinq-matchstat-apish-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT" in IMPORT
    assert 'if: env.TAG !=' in IMPORT and "apish_history_v1" in IMPORT
    assert 'python scripts/apish_cdb_batch.py --collection-run "$COLLECTION_RUN"' in IMPORT
    assert IMPORT.index("matchstat_mode=dry-run") < IMPORT.index('matchstat_dry_run="$dry_id"')
    assert "import_cdb_staged_stats.py" not in IMPORT
    assert "cdb-staged-stats-import.yml" in IMPORT


def test_empty_batch_never_releases_or_dispatches(tmp_path):
    build = dedent(IMPORT.split("run: |\n", 1)[1].split("      - name:", 1)[0])
    env = dict(os.environ, GITHUB_STEP_SUMMARY=str(tmp_path / "summary"), DATA_REPO="private",
               GITHUB_ENV=str(tmp_path / "env"), GITHUB_RUN_ID="11", GITHUB_RUN_ATTEMPT="1", COLLECTION_RUN="")
    subprocess.run(["bash", "-c", "gh(){ exit 99; }; python(){ :; };\n" + build],
                   cwd=tmp_path, env=env, check=True)
    assert "nothing new" in (tmp_path / "summary").read_text()
    assert not (tmp_path / "env").exists()


def test_failed_dry_run_blocks_write_and_success_binds_run_id(tmp_path):
    dispatch = dedent(IMPORT.split("run: |\n", 2)[2].split("      - name:", 1)[0])
    mocks = r"""
sleep(){ :; }
git(){ :; }
python3(){ [[ "$*" == "scripts/cdb_import_code_unchanged.py abc" ]]; }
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


def test_harvest_keys_only_where_the_shared_ledger_counts_them():
    folder = Path(__file__).resolve().parents[1] / ".github/workflows"
    users = {p.stem: p.read_text(encoding="utf8") for p in folder.glob("*.yml")
             if "secrets.ASHATP" in p.read_text(encoding="utf8") or "secrets.ASHWTA" in p.read_text(encoding="utf8")}
    assert set(users) == {"tennis-nightly", "tennis-manual", "apish-manual-collect"}
    assert all("group: blinq-tennis-nightly" in text for text in users.values())
    # No fallback: a missing harvest key stops the run instead of using a key of the research jobs.
    for name, text in users.items():
        assert "secrets.ASH " not in text and "secrets.ASH_B " not in text, name
        assert "secrets.ASHATP" in text and "secrets.ASHWTA" in text
