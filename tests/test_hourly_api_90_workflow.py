"""UTC-anchored shared TennisAPI quota and staged hourly closeout contracts."""
from datetime import datetime, timezone
from pathlib import Path

from scripts.api_hourly_evening import provider_launch_deadline, collection_window
from tbt.providers import shared_budget
from tbt.providers.quota_clock import PROVIDER_RESET_UTC
from tbt.providers.rapidapi import DEFAULT_PROVIDER_REQUEST_RESERVE


ROOT = Path(__file__).resolve().parents[1]
HOURLY = (ROOT / ".github/workflows/data-hourly-quota-gapfill.yml").read_text(encoding="utf-8")
DATA = (ROOT / ".github/workflows/data.yml").read_text(encoding="utf-8")


def test_real_manual_trigger_not_dry_run_by_default():
    assert "workflow_dispatch:" in HOURLY
    assert "default: false" in HOURLY
    assert "gh workflow run" not in HOURLY
    assert '"mode": "statistics"' in HOURLY
    assert '"promote": "false"' in HOURLY


def test_14500_shared_budget_and_guarded_provider_headroom():
    assert shared_budget.PROVIDER_PLAN_LIMIT == 15000
    assert shared_budget.PROVIDER_RESERVE == 500
    assert shared_budget.GLOBAL_CEILING == 14500
    assert shared_budget.PURPOSE_CAPS["history"] == 14500
    assert DEFAULT_PROVIDER_REQUEST_RESERVE == 500
    assert 'budget.get("global_limit") != GLOBAL_CEILING' in HOURLY
    assert 'budget.get("reserved_provider_headroom") != PROVIDER_RESERVE' in HOURLY
    assert 'remaining != max(0, GLOBAL_CEILING - spent)' in HOURLY
    assert 'budget.get("schema") != 2' in HOURLY
    assert 'budget.get("window") != PROVIDER_BUDGET_WINDOW' in HOURLY
    assert 'max(0, NIGHT_HISTORY_CAP - history_spent)' in HOURLY


def test_hourly_writer_and_dual_quota_guards():
    assert 'group: tbt-hourly-api-gapfill-orchestrator' in HOURLY
    assert 'if active:' in HOURLY
    assert 'check_writers()' in HOURLY
    assert 'min(5000, remaining, history_remaining)' in HOURLY
    assert '(( 10#$MAX_REQUESTS <= 5000 ))' in DATA
    assert 'Hourly autofill cap is 5000' in DATA
    assert 'group: tbt-crossrepo-writer-${{ github.run_id }}' in DATA
    assert 'BLINQ_PROVIDER_REQUEST_RESERVE=500' in DATA
    assert 'BLINQ_RAPIDAPI_MAX_RPS=6' in DATA
    assert '"hourly_autofill": "true"' in HOURLY
    assert 'BLINQ_REQUIRE_PROVIDER_RATE_LIMIT_HEADER' in DATA
    assert 'inputs.mode == \'refresh\'' in DATA
    assert '"autofill_stop_at_utc": cutoff.isoformat()' in HOURLY
    assert 'cutoff = window.cutoff' in HOURLY
    assert "if: ${{ github.event_name != 'schedule' || vars.BLINQ_NATIVE_SCHEDULES_ENABLED == 'true' }}" in HOURLY
    assert "tbt.providers.quota_clock.PROVIDER_RESET_UTC" in HOURLY


def test_utc_closeout_launch_deadline_is_independent_of_bratislava_dst():
    # The existing 21:30 SK top-up is still early enough in both seasons.
    for day, utc_local_topup in (("2026-01-12", 20), ("2026-07-12", 19)):
        start = datetime.fromisoformat(f"{day}T{utc_local_topup}:30:00+00:00")
        assert collection_window(start).cutoff == start.replace(hour=21)
        assert provider_launch_deadline(start) == start.replace(hour=21, minute=15)


def test_refresh_pipeline_and_standing_contract_use_shared_14500_ceiling():
    # Prevent the workflow accepting 14,500 while the inner parser rejects it.
    pipeline = (ROOT / "scripts/pipeline.py").read_text(encoding="utf-8")
    assert 'parser.add_argument("--max-requests", type=int, default=14500)' in pipeline
    assert 'if not 1 <= args.max_requests <= 14500:' in pipeline
    assert 'parser.error("refresh allowance must be 1..14500")' in pipeline
    assert "14700" not in pipeline
    agents = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
    assert "**14,500 global BlinQ ceiling**" in agents
    assert "**500 reserved**" in agents
    assert f"**{PROVIDER_RESET_UTC:%H:%M} UTC**" in agents
    assert "**14,550 global BlinQ ceiling**" not in agents

