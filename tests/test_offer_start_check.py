from datetime import datetime
import json
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

import offer_start_check as check
import telegram_offer_publisher as tg

ZONE = ZoneInfo("Europe/Bratislava")


def stamp(day, clock):
    return datetime.fromisoformat(f"{day}T{clock}:00").replace(tzinfo=ZONE)


def fixture(day="2026-12-01", start="07:00", issued="05:44", section="top_daily", market="match_winner"):
    key = {"top_daily": "top_daily_picks", "value": "value_picks", "ace": "ace_picks"}[section]
    common = {"selection_id": "sample-p1", "market": market, "betting_day": day}
    card = {"event_id": "synthetic-private-event", **common,
            "scheduled_at": stamp(day, start).isoformat() if start else None}
    publication = {**common, "section": section, "publication_status": "published",
                   "issued_at": stamp(day, issued).isoformat() if issued else None}
    snapshot = {"schema": 1, "confirmed_only": True, "betting_day": day,
                # Confirmation may be regenerated later; never compare against this time.
                "generated_at": stamp(day, "08:00").isoformat(),
                **{name: [] for name in check.KEYS}}
    snapshot[key].append(card)
    return snapshot, [{"event_id": card["event_id"], "market_publications": [publication]}]


@pytest.mark.parametrize("day", ["2026-12-01", "2026-07-01", "2026-03-29", "2026-10-25"])
def test_0544_confirmed_well_before_0700_is_green_in_both_offset_regimes(day):
    report, details = check.audit_confirmed_offer(*fixture(day=day))
    assert report["status"] == "VERIFIED"
    assert report["checked"] == 1
    assert not any(details.values())


@pytest.mark.parametrize("key,market", [("value", "match_winner"), ("ace", "aces")])
def test_value_and_player_aces_are_counted(key, market):
    report, _ = check.audit_confirmed_offer(*fixture(section=key, market=market))
    assert report["checked"] == 1


def test_equal_to_start_is_a_violation_and_public_alarm_is_redacted(capsys, tmp_path):
    snapshot, ledger = fixture(start="07:00", issued="07:00")
    out = tmp_path / "private.json"
    with pytest.raises(RuntimeError, match="issuance violation"):
        check.emit_offer_start_check(snapshot, ledger, private_report=out)
    stdout, stderr = capsys.readouterr()
    report = json.loads(stdout)["offer_start_check"]
    assert report["status"] == "VIOLATION" and report["started_by_issuance"] == 1
    assert "offer_start_check" in stderr
    assert "synthetic-private-event" not in stdout + stderr
    assert "synthetic-private-event" in out.read_text()
    assert out.stat().st_mode & 0o777 == 0o600


def test_0550_start_is_excluded_even_when_confirmed_earlier():
    report, _ = check.audit_confirmed_offer(*fixture(start="05:50", issued="05:44"))
    assert report["before_selection_0601"] == 1
    assert report["started_by_issuance"] == 0
    assert report["status"] == "VIOLATION"


@pytest.mark.parametrize("start,issued,missing", [
    (None, "05:44", "missing_start"), ("07:00", None, "missing_issued_at"),
])
def test_unknown_evidence_not_green(start, issued, missing):
    report, _ = check.audit_confirmed_offer(*fixture(start=start, issued=issued))
    assert report["status"] == "INCOMPLETE" and report[missing] == 1


def test_frozen_start_disagreement_is_unknown_not_replaced_by_live_estimate():
    snapshot, ledger = fixture()
    ledger[0]["market_publications"][0]["issued_snapshot"] = {
        "scheduled_at": stamp("2026-12-01", "07:15").isoformat()}
    report, _ = check.audit_confirmed_offer(snapshot, ledger)
    assert report["missing_start"] == 1 and report["status"] == "INCOMPLETE"


def test_offer_send_race_cannot_send_started_reserved_pick(tmp_path, monkeypatch):
    day = "2026-12-01"
    ident = f"{day}:daily:0620"
    (tmp_path / "ready").write_text(ident)
    tg.save(tmp_path / "state.json", {"attempts": {ident: {"status": "reserved",
        "rows": [{"scheduled_at": stamp(day, "07:00").isoformat()}]}}})
    monkeypatch.setenv("TGB", "synthetic")
    monkeypatch.setenv("TGCH", "synthetic")
    calls = []
    monkeypatch.setattr(tg.urllib.request, "urlopen", lambda *a, **k: calls.append(a))
    with pytest.raises(RuntimeError, match="start-time guard"):
        tg.send(SimpleNamespace(output=tmp_path, now=stamp(day, "07:00").isoformat()))
    assert not calls


def test_snapshot_readback_must_match_exact_persisted_ledger_bytes(monkeypatch):
    import hashlib
    import confirm_prediction_publication as confirm

    snapshot, ledger = fixture()
    for key in ("prime_picks", "sg_picks", "doubles_picks"):
        snapshot[key] = []
    snapshot["totals"] = {key: len(rows) for key, rows in snapshot.items() if isinstance(rows, list)}
    raw = json.dumps(ledger).encode()

    class Release:
        def __init__(self, _repo, _tag, path):
            self.path = path

        def download(self, *, extra_names, required_names, require_bundle_manifest):
            assert extra_names == required_names == ("daily_offer_snapshot.json", "ledger.json")
            assert require_bundle_manifest is True
            (self.path / "daily_offer_snapshot.json").write_text(json.dumps(snapshot))
            (self.path / "ledger.json").write_bytes(raw)

    monkeypatch.setattr(confirm, "ReleaseStore", Release)
    remote = {}
    counts = confirm.verify_uploaded_offer_snapshot(
        "synthetic/repo", snapshot, ledger_sha256=hashlib.sha256(raw).hexdigest(),
        remote_start_inputs=remote,
    )
    assert counts["status"] == "verified" and remote["snapshot"] == snapshot
    with pytest.raises(RuntimeError, match="ledger read-back mismatch"):
        confirm.verify_uploaded_offer_snapshot(
            "synthetic/repo", snapshot, ledger_sha256="0" * 64, remote_start_inputs={},
        )


def test_stale_reservation_from_another_betting_day_cannot_send(tmp_path, monkeypatch):
    (tmp_path / "ready").write_text("2026-11-30:daily:0620")
    monkeypatch.setenv("TGB", "synthetic")
    monkeypatch.setenv("TGCH", "synthetic")
    calls = []
    monkeypatch.setattr(tg.urllib.request, "urlopen", lambda *a, **k: calls.append(a))
    with pytest.raises(RuntimeError, match="different day"):
        tg.send(SimpleNamespace(output=tmp_path, now=stamp("2026-12-01", "06:20").isoformat()))
    assert not calls


def _recovery_feed(rows, now):
    feed = {"generated_at": now.isoformat(), "top_daily_picks": rows, "value_picks": [],
            "ace_picks": [], "prime_picks": []}
    for row in rows:
        row["betting"] = {"provider_id": 1, "odds_price_at": now.isoformat()}
    return feed


def _row(day, start, sid):
    return {"event_id": "synthetic-" + sid, "selection_id": sid, "market": "match_winner",
            "betting_day": day, "scheduled_at": stamp(day, start).isoformat()}


def _run_fresh(tmp_path, feed, ledger, now):
    import morning_recovery
    path, lpath = tmp_path / "feed.json", tmp_path / "ledger.json"
    raw = json.dumps(feed).encode()
    path.write_bytes(raw)
    if ledger is not None:
        lpath.write_text(json.dumps(ledger))
    morning_recovery.fresh(path, now, lpath)
    return raw, json.loads(path.read_bytes())


@pytest.mark.parametrize("start", ["06:59", "07:00"])
def test_off_recovery_keeps_main_bytes(tmp_path, monkeypatch, start):
    monkeypatch.setenv("TBT_MORNING_EARLY_PUBLICATION", "false")
    day = "2026-12-01"
    now = stamp(day, "07:00")
    feed = _recovery_feed([_row(day, "09:00", "later")], now)
    feed["sg_picks"] = [{**_row(day, "10:00", "supplement"), "start_time": stamp(day, start).isoformat()}]
    raw, after = _run_fresh(tmp_path, feed, None, now)
    assert (tmp_path / "feed.json").read_bytes() == raw
    assert after == feed


@pytest.mark.parametrize("start", ["06:59", "07:00"])
def test_on_recovery_filters_started_new_card(tmp_path, monkeypatch, capsys, start):
    monkeypatch.setenv("TBT_MORNING_EARLY_PUBLICATION", "true")
    day = "2026-12-01"
    now = stamp(day, "07:00")
    feed = _recovery_feed([_row(day, "09:00", "later")], now)
    feed["sg_picks"] = [{**_row(day, "10:00", "supplement"), "start_time": stamp(day, start).isoformat()}]
    _, after = _run_fresh(tmp_path, feed, [], now)
    assert after["top_daily_picks"] == feed["top_daily_picks"]
    assert after["sg_picks"] == []
    assert "dropped 1" in capsys.readouterr().err


def test_on_keeps_exact_issued_started_row(tmp_path, monkeypatch):
    from morning_recovery import verify_new_offer_starts
    monkeypatch.setenv("TBT_MORNING_EARLY_PUBLICATION", "true")
    feed, ledger = fixture()
    now = stamp(feed["betting_day"], "07:00")
    assert verify_new_offer_starts(feed, ledger, now) == 0
    assert len(feed["top_daily_picks"]) == 1


@pytest.mark.parametrize("ledger", [None, [], [{"event_id": "other", "market_publications": []}]])
def test_on_empty_or_partial_ledger_never_empties_the_day(tmp_path, monkeypatch, capsys, ledger):
    monkeypatch.setenv("TBT_MORNING_EARLY_PUBLICATION", "true")
    day = "2026-12-01"
    now = stamp(day, "07:00")
    feed = _recovery_feed([_row(day, "06:30", "a"), {**_row(day, "06:00", "b"), "scheduled_at": None}], now)
    raw, after = _run_fresh(tmp_path, feed, ledger, now)
    assert after == feed
    assert (tmp_path / "feed.json").read_bytes() == raw
    assert "all new cards started or invalid" in capsys.readouterr().err


def _rescheduled():
    snapshot, ledger = fixture()
    ledger[0]["market_publications"][0]["issued_snapshot"] = {
        "scheduled_at": stamp("2026-12-01", "07:15").isoformat()}
    return snapshot, ledger


@pytest.mark.parametrize("case", ["rescheduled", "no_issued_at"])
def test_off_incomplete_evidence_reports_and_confirmation_continues(monkeypatch, capsys, case):
    monkeypatch.delenv("TBT_MORNING_EARLY_PUBLICATION", raising=False)
    pair = _rescheduled() if case == "rescheduled" else fixture(issued=None)
    report = check.emit_offer_start_check(*pair)
    assert report["status"] == "INCOMPLETE"
    assert "incomplete issuance evidence" in capsys.readouterr().err


def test_on_incomplete_evidence_fails_closed(monkeypatch):
    monkeypatch.setenv("TBT_MORNING_EARLY_PUBLICATION", "true")
    with pytest.raises(RuntimeError, match="complete issuance evidence"):
        check.emit_offer_start_check(*_rescheduled())


@pytest.mark.parametrize("flag", [None, "true"])
def test_violation_still_raises_regardless_of_flag(monkeypatch, flag):
    if flag:
        monkeypatch.setenv("TBT_MORNING_EARLY_PUBLICATION", flag)
    else:
        monkeypatch.delenv("TBT_MORNING_EARLY_PUBLICATION", raising=False)
    with pytest.raises(RuntimeError, match="issuance violation"):
        check.emit_offer_start_check(*fixture(start="07:00", issued="07:00"))

@pytest.mark.parametrize("day", ["2026-12-01", "2027-03-28", "2027-10-31"])
def test_0545_recovery_honours_0601_selection(tmp_path, monkeypatch, day):
    monkeypatch.setenv("TBT_MORNING_EARLY_PUBLICATION", "true")
    from morning_clock import morning_publication_delay, morning_selection_now
    now = stamp(day, "05:45")
    assert morning_publication_delay(now) == 0
    assert morning_selection_now(now) == stamp(day, "06:01")
    future = _recovery_feed([_row(day, "09:00", "future")], now)
    raw, after = _run_fresh(tmp_path, future, [], now)
    assert json.loads(raw) == after
    early = _recovery_feed([_row(day, "05:50", "early"), _row(day, "09:00", "future")], now)
    _, after = _run_fresh(tmp_path, early, [], now)
    assert after["top_daily_picks"] == early["top_daily_picks"][1:]

def test_recovery_rejects_replay_missing_an_issued_card(tmp_path, monkeypatch):
    monkeypatch.setenv("TBT_MORNING_EARLY_PUBLICATION", "true")
    day = "2026-12-01"
    _, ledger = fixture(day)
    now = stamp(day, "07:00")
    feed = _recovery_feed([_row(day, "09:00", "different")], now)
    with pytest.raises(RuntimeError, match="omits an already-issued"):
        _run_fresh(tmp_path, feed, ledger, now)


@pytest.mark.parametrize("card_start,ledger_start,allowed", [
    ("06:07", "07:00", False), ("07:00", "06:07", False), ("06:10", "06:10", True),
])
def test_preupload_recovery_reserve(tmp_path, monkeypatch, capsys, card_start, ledger_start, allowed):
    monkeypatch.setenv("TBT_MORNING_EARLY_PUBLICATION", "true")
    day = "2026-12-01"
    now = stamp(day, "06:04")
    feed = _recovery_feed([_row(day, card_start, "candidate"), _row(day, "09:00", "safe")], now)
    ledger = [_row(day, ledger_start, "candidate")]
    _, after = _run_fresh(tmp_path, feed, ledger, now)
    assert after["top_daily_picks"] == (feed["top_daily_picks"] if allowed else feed["top_daily_picks"][1:])
    if not allowed:
        assert "dropped 1" in capsys.readouterr().err

def test_all_new_removed_keeps_issued_card(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("TBT_MORNING_EARLY_PUBLICATION", "true")
    day = "2026-12-01"
    feed, ledger = fixture(day)
    now = stamp(day, "07:00")
    feed["generated_at"] = now.isoformat()
    original = feed["top_daily_picks"][0].copy()
    new = _row(day, "07:03", "new")
    new["betting"] = {"provider_id": 1, "odds_price_at": now.isoformat()}
    feed["top_daily_picks"].append(new)
    _, after = _run_fresh(tmp_path, feed, ledger, now)
    assert after["top_daily_picks"] == [original]
    assert "dropped 1" in capsys.readouterr().err


def test_on_invalid_structure_is_fail_closed(tmp_path, monkeypatch):
    monkeypatch.setenv("TBT_MORNING_EARLY_PUBLICATION", "true")
    day = "2026-12-01"
    now = stamp(day, "06:04")
    feed = _recovery_feed([_row(day, "09:00", "safe")], now)
    feed["sg_picks"] = [None]
    with pytest.raises(RuntimeError, match="Invalid offer section or card"):
        _run_fresh(tmp_path, feed, [], now)
    assert (tmp_path / "feed.json").read_bytes() == json.dumps(feed).encode()


def _dayless_issued_ace(current_start, frozen_start):
    snapshot, ledger = fixture(section="ace", market="aces", day="2026-12-07")
    card = snapshot["ace_picks"][0]
    card.pop("betting_day")
    card["scheduled_at"] = current_start
    ledger[0]["scheduled_at"] = current_start
    pub = ledger[0]["market_publications"][0]
    pub.pop("betting_day")
    pub["issued_at"] = "2026-12-06T05:08:00+00:00"
    pub["issued_snapshot"] = {"scheduled_at": frozen_start}
    return snapshot, ledger


def test_rescheduled_legacy_ace_cannot_roll_into_a_new_sealed_offer():
    from copy import deepcopy
    from tbt.services.publication import (
        build_confirmed_daily_offer_snapshot, daily_telegram_offer_locked, final_offer_digest,
    )

    # Both starts are 04:00 Bratislava: their betting day is the previous date.
    feed, ledger = _dayless_issued_ace("2026-12-08T03:00:00+00:00", "2026-12-07T03:00:00+00:00")
    feed_before, ledger_before = deepcopy(feed), deepcopy(ledger)
    now = stamp("2026-12-07", "07:06")
    final = build_confirmed_daily_offer_snapshot(feed, ledger, now=now)
    assert final["betting_day"] == "2026-12-07"
    assert final["ace_picks"] == []
    assert final["totals"]["ace_picks"] == 0
    assert final["final_offer"]["premium_sha256"] == final_offer_digest(final)
    assert check.audit_confirmed_offer(final, ledger)[0]["status"] == "VERIFIED"
    assert not daily_telegram_offer_locked(ledger, now=now)
    assert daily_telegram_offer_locked(ledger, now=stamp("2026-12-06", "07:06"))
    assert feed == feed_before and ledger == ledger_before


def test_same_day_schedule_disagreement_still_fails_start_verification():
    from tbt.services.publication import build_confirmed_daily_offer_snapshot, daily_telegram_offer_locked

    feed, ledger = _dayless_issued_ace("2026-12-07T11:00:00+00:00", "2026-12-07T10:00:00+00:00")
    now = stamp("2026-12-07", "07:06")
    final = build_confirmed_daily_offer_snapshot(feed, ledger, now=now)
    assert len(final["ace_picks"]) == 1
    assert daily_telegram_offer_locked(ledger, now=now)
    report, _ = check.audit_confirmed_offer(final, ledger)
    assert report["status"] == "INCOMPLETE" and report["missing_start"] == 1
