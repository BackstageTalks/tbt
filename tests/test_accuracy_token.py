from pathlib import Path
import subprocess

import yaml


def test_compute_token_and_empty_guard():
    path = Path(__file__).resolve().parents[1] / ".github/workflows/top-value-accuracy.yml"
    steps = yaml.safe_load(path.read_text())["jobs"]["report"]["steps"]
    compute = next(s for s in steps if "top_value_accuracy.py" in s.get("run", ""))
    assert compute["env"]["GH_TOKEN"] == "${{ secrets.TBT_DATA_GH_TOKEN }}"
    result = subprocess.run(["/bin/bash", "-ec", compute["run"]], env={"GH_TOKEN": "", "PATH": "/nonexistent"},
                            capture_output=True, text=True)
    assert result.returncode == 1
    assert "Missing TBT_DATA_GH_TOKEN" in result.stdout
