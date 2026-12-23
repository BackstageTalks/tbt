"""Native teardown must not turn finished CDB work into a failure, or hide a real one."""
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).parents[1]
CRASH = "import atexit, os\natexit.register(os.abort)\nfrom _clean_exit import run\n"


def _run(body):
    return subprocess.run([sys.executable, "-c", CRASH + body], cwd=ROOT / "scripts",
                          capture_output=True, text=True)


def test_finished_work_survives_teardown_abort():
    result = _run("run(lambda: print('verified'))")
    assert (result.returncode, result.stdout) == (0, "verified\n")


@pytest.mark.parametrize("failure", ["raise SystemExit('readback did not match')", "raise ValueError('x')",
                                     "raise SystemExit(1)"])
def test_real_failure_still_fails(failure):
    assert _run(f"def main():\n    {failure}\nrun(main)").returncode != 0


@pytest.mark.parametrize("name", ["import_cdb_staged_stats.py", "import_offline_linked_serve_return.py",
                                  "link_offline_serve_return.py"])
def test_cdb_importers_use_it(name):
    assert (ROOT / "scripts" / name).read_text(encoding="utf-8").rstrip().endswith("run(main)")
