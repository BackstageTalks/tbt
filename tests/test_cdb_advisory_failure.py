"""Execute only the local validation and diagnostic fragment with a fake reporter."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import textwrap

import pytest


@pytest.mark.skipif(not shutil.which("jq") or not shutil.which("bash"), reason="requires runner tools")
@pytest.mark.parametrize("balance,output,code", [
    (2842, '{"phase":"day","global_remaining":2842}', 0),
    (2842, '{"phase":"day","global_remaining":2842}', 1),
    (2842, '{', 0), (2842, '', 0), (2842, '{}', 0),
    (14501, '{}', 0), (-1, '{}', 0),
])
def test_quota_gate_survives_diagnostic_failure(tmp_path, balance, output, code):
    source = (Path(__file__).parents[1] / ".github/workflows/cdb-fill.yml").read_text()
    start = source.index("          jq -e '.ok == true and (.budget.itf_daily_limit")
    stop = source.index("          gh release download", start)
    assert "set -euo pipefail" in source[:start].rsplit("run: |", 1)[1]
    diagnostic = textwrap.dedent(source[start:stop])
    summary = next(line.strip() for line in source.splitlines() if "jq -s --argjson opening" in line)
    (tmp_path / "auto-budget.json").write_text(json.dumps({"ok": True, "budget": {
        "itf_daily_limit": 9000, "global_limit": 14500, "global_remaining": balance}}))
    (tmp_path / "download_report.json").write_text('{"used_calls":0}')
    (tmp_path / "statistics_readback.json").write_text('{"persisted_new_values_by_field":{}}')
    shell = """set -euo pipefail
root=$RUNNER_TEMP
python() { echo "$REPORT"; return "$CODE"; }
""" + diagnostic + summary
    result = subprocess.run(["bash", "-c", shell], cwd=tmp_path, capture_output=True,
                            env=dict(os.environ, RUNNER_TEMP=str(tmp_path), REPORT=output, CODE=str(code)))
    path = tmp_path / "summary.json"
    if not 0 <= balance <= 14500:
        assert result.returncode and not path.exists()
        return
    assert result.returncode == 0
    data = json.loads(path.read_text())
    assert data["used_calls"] == 0 and data["persisted_new_values_by_field"] == {}
    if code or "phase" not in output:
        assert data["opening_budget"] == {"status": "unavailable"}
    else:
        assert data["opening_budget"] == json.loads(output)
