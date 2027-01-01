"""Offline acceptance of the actual daily orchestration shell (no gh calls)."""
import os
from pathlib import Path
import subprocess
import tempfile
import textwrap
import unittest

WORKFLOW = Path(__file__).resolve().parents[1] / ".github/workflows/matchstat-daily.yml"

STUBS = r"""
date() {
    case "$*" in
        +%F)
            printf '%s\n' "$LOCAL_DAY"
            printf 'local-day\n' >> "$TRACE"
            ;;
        '-u +%Y-%m-%dT%H:%M:%SZ')
            # Every subsequent timestamp is already on the following UTC day.
            printf '%s\n' '2027-01-02T23:59:59Z'
            ;;
        *) echo "Unexpected date args: $*" >&2; return 90 ;;
    esac
}
sleep() { :; }
gh() {
    case "$1 $2" in
      'workflow run') printf '%s\n' "$*" >> "$TRACE" ;;
      'api '*)
        case "$2" in
          */actions/workflows/*/runs\?*) printf '123\n' ;;
          */actions/runs/123) printf 'completed success\n' ;;
          */releases/tags/*) echo 'HTTP 404' >&2; return 1 ;;
          *) echo "Unexpected API path: $2" >&2; return 91 ;;
        esac
        ;;
      *) echo "Unexpected gh command: $*" >&2; return 92 ;;
    esac
}
"""


def run_shell(local_day, skip_collect=False):
    # Extract the real single run block, not a copied implementation.
    block = WORKFLOW.read_text().split("        run: |\n", 1)[1]
    command = STUBS + "\n" + textwrap.dedent(block)
    with tempfile.TemporaryDirectory() as directory:
        root = Path(directory)
        trace = root / "trace"
        env = dict(os.environ, LOCAL_DAY=local_day, TRACE=str(trace),
                   GITHUB_STEP_SUMMARY=str(root / "summary"), REPO="offline/repo",
                   GITHUB_RUN_ID="42", DATA_TOKEN="offline", GH_TOKEN="offline",
                   SKIP_COLLECT=str(skip_collect).lower())
        out = subprocess.run(["bash", "-c", command], cwd=root, env=env,
                             capture_output=True, text=True, timeout=10)
        if out.returncode:
            raise AssertionError(out.stdout + out.stderr)
        lines = trace.read_text().splitlines()
        assert lines.count("local-day") == 1, lines
        runs = [line for line in lines if line.startswith("workflow run ")]
        collects = [line for line in runs if "-f mode=collect " in line]
        builds = [line for line in runs if "-f mode=build " in line]
        assert len(builds) == 1, runs
        assert len(collects) == (0 if skip_collect else 1), runs
        if collects:
            assert "-f max_requests=50 " in collects[0], collects[0]
            assert collects[0].split("-f year=")[1] == builds[0].split("-f year=")[1]
        return int(builds[0].split("-f year=")[1])


class MatchstatDailyRollover(unittest.TestCase):
    def test_every_day_starts_with_its_own_season(self):
        self.assertEqual(run_shell("2026-12-31"), 2026)
        for day in range(1, 32):
            self.assertEqual(run_shell(f"2027-01-{day:02d}"), 2027)
        self.assertEqual(run_shell("2027-02-01"), 2027)
        self.assertEqual(run_shell("2028-01-02"), 2028)

    def test_skip_collect_is_build_only(self):
        self.assertEqual(run_shell("2027-01-02", skip_collect=True), 2027)

    def test_daily_collection_passes_the_previous_season(self):
        text = (WORKFLOW.parent / "matchstat-bulk-collect.yml").read_text()
        block = text[text.index("          extra=()"):text.index("          python scripts/matchstat_bulk_collect.py --year \"$IN_YEAR\" \\\n            --max-requests \"$IN_MAX\"")]
        for corr, has_previous, expected in (("c42", True, True), ("c42", False, False), ("", True, False)):
            with tempfile.TemporaryDirectory() as directory:
                if has_previous:
                    (Path(directory) / "work/history").mkdir(parents=True)
                    (Path(directory) / "work/history/history-2026.parquet").touch()
                out = subprocess.run(["bash", "-euo", "pipefail", "-c", textwrap.dedent(block) + '\nprintf "%s\\n" "${extra[@]}"'],
                                     cwd=directory, capture_output=True, text=True, check=True,
                                     env=dict(os.environ, IN_YEAR="2027", IN_CORR=corr, IN_STRATEGY="players")).stdout.split()
                self.assertEqual("--previous-history" in out, expected)
                if expected:
                    self.assertEqual(out[-1], "work/history/history-2026.parquet")


if __name__ == "__main__":
    unittest.main()
