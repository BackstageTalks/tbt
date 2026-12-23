"""main moving during the dry-run repeats the dry-run; a write follows only an unchanged main."""
import os
from pathlib import Path
import subprocess
from textwrap import dedent

import pytest

ROOT = Path(__file__).resolve().parents[1] / ".github/workflows"
MOCKS = r"""
sleep(){ :; }
sha256sum(){ echo "$SHA  x"; }
jq(){ echo 3; }
gh(){
  case "$1 $2" in
    "api repos/test/commits/main") n=$(cat n); echo $((n+1)) > n; set -- $HEADS; shift $((n < $# ? n : $#-1)); echo "$1" ;;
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
    text = (ROOT / name).read_text()
    part = 2 if name.startswith("apish") else 1
    return dedent(text.split("run: |\n", part)[part].split("      - name:", 1)[0])


# The API.SH chain reads main once more inside every dispatch.
@pytest.mark.parametrize("name, same, moved, always", [
    ("apish-cdb-import.yml", "a", "a a b b b b b", "a a b b b c c c d"),
    ("matchstat-daily.yml", "a", "a b b b", "a b b c c d"),
])
def test_dry_run_is_repeated_and_write_needs_a_stable_main(tmp_path, name, same, moved, always):
    for heads, dry, write in ((same, 1, 1), (moved, 2, 1), (always, 3, 0)):
        for old in ("calls", "n"):
            (tmp_path / old).write_text("" if old == "calls" else "0")
        env = dict(os.environ, GITHUB_STEP_SUMMARY=str(tmp_path / "summary"), REPO="test", GITHUB_SHA="old",
                   GITHUB_RUN_ID="9", TAG="t", SHA="d" * 64, HEADS=heads, SKIP_COLLECT="true", DATA_TOKEN="x")
        done = subprocess.run(["bash", "-c", MOCKS + _script(name)], cwd=tmp_path, env=env, capture_output=True, text=True)
        calls = (tmp_path / "calls").read_text()
        assert (calls.count("matchstat_mode=dry-run"), calls.count("matchstat_mode=write")) == (dry, write), done.stderr
        assert (done.returncode == 0) is bool(write)
