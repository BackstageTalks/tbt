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
    def test_december_pin(self):
        self.assertEqual(run_shell("2026-12-31"), 2026)

    def test_restart_after_new_year_prior_queue_retained(self):
        self.assertEqual(run_shell("2027-01-01"), 2027)
        self.assertEqual(run_shell("2027-01-02"), 2026)

    def test_all_january_slots_and_zero_backlog_next_current_day(self):
        seasons = [run_shell(f"2027-01-{day:02d}") for day in range(1, 32)]
        self.assertEqual(seasons.count(2026), 15)
        self.assertEqual(seasons.count(2027), 16)
        # Even if the prior-season collector exhausted its queue (zero calls),
        # next day must select the current season, without a second dispatch.
        self.assertEqual(run_shell("2027-01-03"), 2027)

    def test_bounded_transition(self):
        self.assertEqual(run_shell("2027-02-01"), 2027)
        self.assertEqual(run_shell("2027-12-02"), 2027)
        self.assertEqual(run_shell("2028-01-02"), 2027)

    def test_skip_collect_is_build_only_even_on_previous_season_day(self):
        self.assertEqual(run_shell("2027-01-02", skip_collect=True), 2027)


if __name__ == "__main__":
    unittest.main()
