"""Static guardrails for the operator-scheduled 06:20 Telegram publishing pipeline."""
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
REQUEST=ROOT/"docs/cron/telegram-daily-offer-0620.json"
WORKFLOW=ROOT/".github/workflows/telegram-daily-offer.yml"


def test_cron_dispatch_contract_is_daylight_saving_aware_and_data_free():
    config=json.loads(REQUEST.read_text(encoding="utf-8"))
    assert config["enabled_in_external_scheduler"] is False
    assert config["schedule"]=={
        "cron":"20 6 * * *","timezone":"Europe/Bratislava","dst_aware":True}
    request=config["request"]
    assert request["method"]=="POST"
    assert request["url"]=="https://api.github.com/repos/BackstageTalks/tbt/dispatches"
    assert request["json_body"]=={"event_type":"telegram-daily-offer-tick"}
    assert request["success_http_status"]==204
    assert request["headers"]["Authorization"]=="Bearer <EXTERNAL_CRON_GITHUB_TOKEN>"
    assert "daily_offer_snapshot" not in json.dumps(request)
    assert "TGB" not in json.dumps(request)
    assert "TGCH" not in json.dumps(request)


def test_daily_workflow_waits_for_data_writers_and_verifies_telegram_receipts():
    text=WORKFLOW.read_text(encoding="utf-8")
    assert "types: [telegram-daily-offer-tick]" in text
    assert "cancel-in-progress: false" in text
    assert "group: blinq-telegram-ledger" in text
    assert 'queue-daily --state .private-telegram/ops/telegram-bot-state.json' in text
    assert 'prepare --daily --config-url' in text
    assert "python scripts/telegram_offer_publisher.py send" in text
    assert "python scripts/telegram_offer_publisher.py mark-sent" in text
    assert "ls-remote origin refs/heads/telegram-bot-state" in text
    # Explicit private finalization replaces the mutable live-website gate.
    assert "MORNING_FINAL_OFFER" in text
    assert "MORNING_WRITER_FINALITY" in text
    assert "verify_final_offer_snapshot" in text
    assert "final_offer_only=True" in text
    assert "api/v1/internal/serving-readback" not in text
    assert "verified_website_morning_parity" not in text
    assert "data pipeline busy" not in text
    assert "BLINQ_GITHUB_ACTIONS_TOKEN" in text
    assert 'sleep 60' in text
    assert "gh workflow run telegram-daily-offer.yml" in text
    assert "\nschedule:" not in text  # external cron is operator-owned


def test_morning_workflow_has_no_third_automatic_more_aces_post():
    text=WORKFLOW.read_text(encoding="utf-8")
    assert "dispatch-more-aces:" not in text
    assert "gh workflow run telegram-more-aces.yml" not in text
    assert "FREE TOP + ESÁ" in text
    assert "python scripts/telegram_offer_publisher.py mark-sent" in text


def test_nov9_telegram_results_one_shot_triggers_only_on_changed_commit_request():
    workflow=(ROOT/".github/workflows/telegram-results.yml").read_text(encoding="utf-8")
    request=json.loads((ROOT/".github/telegram-20261109-postponed-request.json").read_text(encoding="utf-8"))
    assert request["delivery_trigger_revision"]==2
    assert request["betting_day"]=="2026-11-09"
    assert request["original_telegram_message_ids"]==[749,750]
    assert request["provider_requests"]==0
    assert request["archive_writes"] is False
    assert "git fetch origin main --deepen=2" in workflow
    assert 'git cat-file -e "$GITHUB_SHA^"' in workflow
    assert 'git diff-tree --no-commit-id --name-only -r "$GITHUB_SHA^" "$GITHUB_SHA"' in workflow
    assert ".github/telegram-20261109-postponed-request.json" in workflow
    assert "git diff-tree --root" not in workflow
    assert "index(\".github/telegram-20261109-postponed-request.json\")" not in workflow
    assert "--postpone-unverifiable-20261109" in workflow


def test_dated_telegram_recoveries_are_not_live_entrypoints():
    api = (ROOT / "api/function_app.py").read_text(encoding="utf-8")
    for day in ("20261103", "20261104-05", "20261106"):
        assert f'route="v1/internal/telegram/recover-{day}"' not in api
    assert 'route="v1/internal/telegram/reconcile-daily-aces"' in api
    for name in (
        "telegram-20261103-recovery.yml",
        "telegram-20261104-05-original-aces-recovery.yml",
        "telegram-20261105-verified-replay.yml",
        "telegram-20261106-original-aces-recovery.yml",
        "telegram-20261110-refreshed-aces.yml",
        "telegram-results-archive-audit-20261106.yml",
    ):
        assert not (ROOT / ".github/workflows" / name).exists()
    live = (ROOT / ".github/workflows/telegram-results.yml").read_text(encoding="utf-8")
    assert "telegram-20261103-deliver-request.json" not in live
    assert "types: [telegram-results-tick]" in live


def test_confirmed_empty_queue_is_distinct_from_failed_barrier(monkeypatch, capsys):
    import sys
    import textwrap
    from types import SimpleNamespace
    import pytest

    workflow = WORKFLOW.read_text(encoding="utf-8")
    code = textwrap.dedent(workflow.split('if GH_TOKEN="$DATA_TOKEN" python - <<\'PY\'\n', 1)[1]
                           .split("\n          PY\n", 1)[0])
    monkeypatch.setattr(sys, "path", sys.path.copy())
    groups = {}
    publisher = SimpleNamespace(SECTIONS={"top": "top_daily_picks"},
                                snapshot=lambda _: {}, select_groups=lambda *_: groups)
    barrier = SimpleNamespace(verify_final_offer_snapshot=lambda *_: {},
                              verify_live_publication_barrier=lambda *a, **k: {})
    monkeypatch.setitem(sys.modules, "telegram_offer_publisher", publisher)
    monkeypatch.setitem(sys.modules, "telegram_publication_barrier", barrier)
    with pytest.raises(SystemExit) as exc:
        exec(code, {})
    assert exc.value.code == 1
    output = capsys.readouterr().out
    assert "verified_no_eligible_selections" in output and "MORNING_FINAL_SELECTIONS" not in output

    groups["top"] = [{"identity": "private-fixture"}]
    exec(code, {})
    output = capsys.readouterr().out
    assert "MORNING_FINAL_SELECTIONS" in output and "private-fixture" not in output
    assert "MORNING_TELEGRAM_WAIT" not in output

    def busy(*args, **kwargs):
        raise RuntimeError("busy")

    barrier.verify_live_publication_barrier = busy
    with pytest.raises(RuntimeError, match="busy"):
        exec(code, {})
    assert "MORNING_TELEGRAM_WAIT" not in capsys.readouterr().out
