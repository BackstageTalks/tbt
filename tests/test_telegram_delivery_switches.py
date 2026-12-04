"""Offline delivery job and ledger regression cases; no Telegram or storage calls."""
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
import json
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import telegram_daily_results as results
import telegram_more_aces as aces
import telegram_offer_publisher as tg

NOW = datetime(2026, 11, 8, 8, tzinfo=timezone.utc)
URL = "https://unit.invalid/api/v1/ui-config"
OFFER_ID = tg._daily_id(NOW)
RESULTS_ID = "results:2026-11-08"


@pytest.mark.parametrize("offer,results_on", [(False, False), (False, True), (True, False), (True, True)])
def test_independent_verified_config_and_prepare(tmp_path, monkeypatch, capsys, offer, results_on):
    cfg = {"offer_sending_enabled": offer, "results_sending_enabled": results_on,
           "enabled": False, "results_enabled": False}
    monkeypatch.setattr(tg, "config", lambda _: cfg)
    args = SimpleNamespace(now=NOW.isoformat(), config_url=URL,
                           state=tmp_path / "ledger.json", output=tmp_path / "out",
                           daily=True, elite_auto=True, api_url="https://unit.invalid")
    tg.queue_daily(args)
    assert args.state.exists() is offer
    if offer:
        assert tg.load(args.state)["attempts"][OFFER_ID]["status"] == "queued"
    else:
        for daily in (True, False):
            args.daily = daily
            tg.prepare(args)
            assert "offer_disabled" in capsys.readouterr().out
        aces.prepare(args)
        assert "offer_disabled" in capsys.readouterr().out
    tg.save(args.state, {"schema": 1, "attempts": {}})
    capsys.readouterr()
    results.prepare(args)
    assert ("no_unreported_issued_day" if results_on else "results_delivery_disabled") in capsys.readouterr().out
    assert not (args.output / "ready").exists()


def test_verified_old_config_on_but_unavailable_or_malformed_not_on(monkeypatch):
    state = {"storage_available": True, "runtime_configured": True,
             "config": {"telegram_bot": {"enabled": False, "results_enabled": False}}}
    monkeypatch.setattr(tg.urllib.request, "urlopen", lambda *_, **__: BytesIO(json.dumps(state).encode()))
    for kind in tg.SENDING_FIELDS:
        assert tg._live_stop_reason(URL, kind) is None
        field = tg.SENDING_FIELDS[kind]
        state["config"]["telegram_bot"][field] = "false"
        assert tg._live_stop_reason(URL, kind) == "configuration_unavailable"
        state["config"]["telegram_bot"].pop(field)
    state["storage_available"] = False
    assert tg._live_stop_reason(URL, "offer") == "configuration_unavailable"
    state["storage_available"] = True
    state["runtime_configured"] = False
    assert tg._live_stop_reason(URL, "results") == "configuration_unavailable"


def reserve(tmp_path, monkeypatch, ident, decisions):
    args = SimpleNamespace(output=tmp_path, now=NOW.isoformat(), config_url=URL,
                           state=tmp_path / "state.json", elite_auto=True)
    (tmp_path / "ready").write_text(ident)
    tg.save(args.state, {"schema": 1, "attempts": {ident: {
        "status": "reserved", "rows": [{"scheduled_at": "2026-11-08T20:00:00+00:00"}]}}})
    tg.save(tmp_path / "messages.json", [{"audience": "premium", "text": "test one"},
                                        {"audience": "free", "text": "test two"}])
    monkeypatch.setenv("TGB", "mock-token")
    monkeypatch.setenv("TGCH", "mock-chat")
    # This fixture is about stopping the transport, not production release timing.
    monkeypatch.setattr(tg, "EXACT_DAILY_FENCE_FROM", "2099-01-01")
    stop_decisions = iter(decisions)
    monkeypatch.setattr(tg, "_live_stop_reason", lambda *_: next(stop_decisions))
    sent = []
    def mocked_send(req, **_):
        assert req.full_url.endswith("/sendMessage")
        sent.append(req.data)
        return BytesIO(json.dumps({"ok": True, "result": {"message_id": 100 + len(sent)}}).encode())
    monkeypatch.setattr(tg.urllib.request, "urlopen", mocked_send)
    return args, sent


@pytest.mark.parametrize("ident", [OFFER_ID, RESULTS_ID])
@pytest.mark.parametrize("decisions,receipt,reason", [
    (["disabled"], [], "disabled"),
    ([None, "disabled"], [], "disabled"),
    ([None, None, "disabled"], [101], "disabled"),
    ([None, None, "configuration_unavailable"], [101], "configuration_unavailable"),
])
def test_reserved_stop_persists_receipt_and_does_not_replay(
        tmp_path, monkeypatch, ident, decisions, receipt, reason):
    args, sent = reserve(tmp_path, monkeypatch, ident, decisions)
    tg.send(args)
    tg.mark_sent(args)
    entry = tg.load(args.state)["attempts"][ident]
    assert (entry["status"], entry["stop_reason"], entry["message_ids"]) == ("stopped", reason, receipt)
    assert len(sent) == len(receipt)
    monkeypatch.setattr(tg, "_live_stop_reason", lambda *_: None)
    # A new runner may see only the durable state; local receipt files do not constitute the fence.
    (tmp_path / "receipt.json").unlink()
    (tmp_path / "delivery-stopped.json").unlink()
    with pytest.raises(RuntimeError, match="cannot be replayed"):
        tg.send(args)
    if ident == OFFER_ID:
        before = args.state.read_bytes()
        tg.queue_daily(args)
        assert args.state.read_bytes() == before
    assert len(sent) == len(receipt)


def test_full_send_preserves_its_normal_receipt_contract(tmp_path, monkeypatch):
    args, sent = reserve(tmp_path, monkeypatch, RESULTS_ID, [None, None, None])
    tg.send(args)
    tg.mark_sent(args)
    attempt = tg.load(args.state)["attempts"][RESULTS_ID]
    assert len(sent) == 2
    assert attempt["status"] == "sent"
    assert attempt["message_ids"] == [101, 102]
    assert not (tmp_path / "delivery-stopped.json").exists()


def test_incomplete_receipt_without_stop_remains_ambiguous(tmp_path, monkeypatch):
    args, _ = reserve(tmp_path, monkeypatch, OFFER_ID, [])
    tg.save(tmp_path / "receipt.json", [101])
    with pytest.raises(RuntimeError, match="Incomplete Telegram"):
        tg.mark_sent(args)
    assert tg.load(args.state)["attempts"][OFFER_ID]["status"] == "reserved"


def test_telegram_offer_checks_match_again_after_config_refresh(tmp_path, monkeypatch):
    args, sent = reserve(tmp_path, monkeypatch, OFFER_ID, [])
    order = []

    def config_read(*_):
        order.append("config")
        return None

    def guard(*_, **__):
        order.append("start_guard")
        if order.count("start_guard") == 2:
            raise RuntimeError("match started during live config read")

    monkeypatch.setattr(tg, "_live_stop_reason", config_read)
    monkeypatch.setattr(tg, "guard_telegram_starts", guard)
    with pytest.raises(RuntimeError, match="started during live config"):
        tg.send(args)
    assert order == ["start_guard", "config", "config", "start_guard"]
    assert sent == []
