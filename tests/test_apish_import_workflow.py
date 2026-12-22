"""Both collectors must invoke the same guarded archive-only import."""
import json
from pathlib import Path
import subprocess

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
    if workflow == "tennis-nightly":
        assert "needs: [collect, raptor-import]" in job
        assert text.index("apish_ready=$ash") < text.index("Check TDA independently")


def test_guarded_archive_import():
    assert "workflow_call:" in IMPORT and "workflow_dispatch:" in IMPORT
    assert "blinq-matchstat-apish-$GITHUB_RUN_ID-$GITHUB_RUN_ATTEMPT" in IMPORT
    assert 'if: env.TAG !=' in IMPORT and "apish_history_v1" in IMPORT
    assert 'python scripts/apish_cdb_batch.py --collection-run "$COLLECTION_RUN"' in IMPORT
    assert IMPORT.index("matchstat_mode=dry-run") < IMPORT.index('matchstat_dry_run="$dry_id"')
    assert "import_cdb_staged_stats.py" not in IMPORT
    assert "cdb-staged-stats-import.yml" in IMPORT
