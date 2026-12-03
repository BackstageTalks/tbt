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


def test_recovery_after_start_allows_only_exact_prior_publication():
    from morning_recovery import verify_new_offer_starts

    feed, ledger = fixture()
    now = stamp(feed["betting_day"], "07:00")
    verify_new_offer_starts(feed, ledger, now)
    with pytest.raises(RuntimeError, match="start-time guard"):
        verify_new_offer_starts(feed, [], now)


def test_confirmation_fails_when_issuance_time_is_unknown():
    with pytest.raises(RuntimeError, match="complete issuance evidence"):
        check.emit_offer_start_check(*fixture(issued=None))
