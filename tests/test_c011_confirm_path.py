"""C-011 confirmation path for a 05:44 generation prepared for day D.

The real clock at confirmation (05:5x) is still betting day D-1. Day
attribution (snapshot, Telegram fence, issued authority) must use D while
issued_at stays real, D-1 must never be overwritten, and payloads without
prepared_offer_day (flag OFF) must behave exactly as before.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import telegram_offer_publisher as tg
from morning_recovery import same_day
from test_r55_daily_offer_snapshot import publication_for, winner_row
from tbt.services.feed import visible_feed
from tbt.services.issued_authority import build_confirmed_authority, validate_authority
from tbt.services.publication import (
    assert_no_prepared_offer_regression,
    build_confirmed_daily_offer_snapshot,
    build_daily_offer_snapshot,
    carry_forward_prepared_offer,
    prepared_offer_clock,
    validate_no_late_telegram_offer_rows,
)

ZONE = ZoneInfo("Europe/Bratislava")
# CET, CEST, and both DST-transition Sundays; all after the TG fence activation.
DAYS = ["2026-12-02", "2027-07-02", "2027-03-28", "2027-10-31"]
C = {"sections": {"top": True, "value": True, "aces": True},
     "free_top_pick": False, "include_started": False, "max_per_section": 0}


def local(day, clock):
    return datetime.fromisoformat(f"{day}T{clock}").replace(tzinfo=ZONE).astimezone(timezone.utc)


def prev(day):
    return (datetime.fromisoformat(day) - timedelta(days=1)).date().isoformat()


def top(event, day, clock):
    row = winner_row(event, local(day, clock).isoformat(), selection="Alpha",
                     odds=1.70, day=day)
    row["probability"] = row["blinq_probability"] = 0.70
    row["surface"] = "hard"
    return row


def scenario(day):
    """D-1 issued board + new D candidate rows, generated 05:44 on D."""
    old = top("old", prev(day), "20:00:00")          # issued yesterday
    old_unissued = top("old-x", prev(day), "21:00:00")
    new = top("new", day, "12:00:00")
    ledger = [
        {"event_id": "old", "market_publications": [publication_for(old, "top_daily")]},
        {"event_id": "old-x", "market_publications": [
            publication_for(old_unissued, "top_daily", issued=False)]},
        {"event_id": "new", "market_publications": [publication_for(new, "top_daily")]},
    ]
    feed = {"schema": 1, "generated_at": local(day, "05:44:00").isoformat(),
            "upcoming": [], "results": [], "prepared_offer_day": day,
            "top_daily_picks": [new], "value_picks": [], "ace_picks": [],
            "sg_picks": [], "prime_picks": [], "doubles_picks": [],
            "market_selection": {}}
    prior = {"schema": 1, "confirmed_only": True, "betting_day": prev(day),
             "top_daily_picks": [old, old_unissued]}
    return feed, prior, ledger


@pytest.mark.parametrize("day", DAYS)
def test_offer_clock_only_for_valid_prepared_feed_before_0600(day):
    feed, _, _ = scenario(day)
    now = local(day, "05:52:00")
    assert prepared_offer_clock(feed, now) == local(day, "06:00:00")
    after = local(day, "06:00:00")
    assert prepared_offer_clock(feed, after) is after
    legacy = {k: v for k, v in feed.items() if k != "prepared_offer_day"}
    assert prepared_offer_clock(legacy, now) is now           # flag OFF: identity
    assert prepared_offer_clock({**feed, "prepared_offer_day": prev(day)}, now) is now
    assert prepared_offer_clock({**feed, "generated_at": local(day, "04:59:00").isoformat()},
                                now) is now


@pytest.mark.parametrize("day", DAYS)
def test_feed_keeps_d1_issued_board_until_0600_and_serves_d_from_060000(day):
    feed, prior, ledger = scenario(day)
    now = local(day, "05:44:00")
    merged, report = carry_forward_prepared_offer(
        feed, [prior], ledger, now=now, offer_now=prepared_offer_clock(feed, now))
    ids = [r["event_id"] for r in merged["top_daily_picks"]]
    assert ids == ["old", "new"]                 # never-issued D-1 row not added
    assert report["previous_day_issued_kept"]["top_daily_picks"] == 1
    validate_no_late_telegram_offer_rows(merged, ledger, now=now)
    before = visible_feed(merged, now=local(day, "05:59:59"))
    assert before["daily_offer_day"] == prev(day) and before["stale"] is False
    assert [r["event_id"] for r in before["top_daily_picks"]] == ["old"]
    at = visible_feed(merged, now=local(day, "06:00:00"))
    assert at["daily_offer_day"] == day and at["stale"] is False
    assert [r["event_id"] for r in at["top_daily_picks"]] == ["new"]


@pytest.mark.parametrize("day", DAYS)
def test_confirmed_snapshot_is_day_d_carries_prepared_day_and_real_clock(day):
    feed, _, ledger = scenario(day)
    now = local(day, "05:52:00")
    snap = build_confirmed_daily_offer_snapshot(
        feed, ledger, now=now, offer_day_now=prepared_offer_clock(feed, now))
    assert snap["betting_day"] == day and snap["final_offer"]["betting_day"] == day
    assert snap["prepared_offer_day"] == day
    assert snap["generated_at"] == now.isoformat()  # real confirmation time
    assert [r["event_id"] for r in snap["top_daily_picks"]] == ["new"]
    # Before the fix the real clock built a D-1 snapshot that dropped D.
    legacy = build_confirmed_daily_offer_snapshot(feed, ledger, now=now)
    assert legacy["betting_day"] == prev(day) and legacy["top_daily_picks"] == []


@pytest.mark.parametrize("day", DAYS)
def test_telegram_accepts_d_only_from_its_normal_time(day):
    feed, _, ledger = scenario(day)
    now = local(day, "05:52:00")
    snap = build_confirmed_daily_offer_snapshot(
        feed, ledger, now=now, offer_day_now=prepared_offer_clock(feed, now))
    groups = tg.select_groups(snap, C, local(day, "06:20:00"))
    assert [r["event_id"] for r in groups["top"]] == ["new"]
    with pytest.raises(RuntimeError, match="Wrong betting day"):
        tg.select_groups(snap, C, local(day, "05:58:00"))
    without = {k: v for k, v in snap.items() if k != "prepared_offer_day"}
    with pytest.raises(RuntimeError, match="Wrong betting day"):
        tg.select_groups(without, C, local(day, "06:20:00"))


@pytest.mark.parametrize("day", DAYS)
def test_fence_uses_offer_day_not_yesterdays_sent_reservation(day):
    feed, prior, ledger = scenario(day)
    now = local(day, "05:52:00")
    clock = prepared_offer_clock(feed, now)
    snap = build_confirmed_daily_offer_snapshot(feed, ledger, now=now, offer_day_now=clock)
    sent_at = local(prev(day), "06:20:00")
    state = {"schema": 1, "attempts": {f"{prev(day)}:daily:0620": {
        "status": "sent", "reserved_at": sent_at.isoformat(),
        "rows": [tg.result_reference(prior["top_daily_picks"][0], "top")]}}}
    assert tg.verify_frozen_daily_offer(snap, state, clock)["status"] == "not_reserved"
    with pytest.raises(RuntimeError):
        tg.verify_frozen_daily_offer(snap, state, now)  # pre-fix behaviour


@pytest.mark.parametrize("day", DAYS)
def test_issued_authority_targets_d_and_validates_on_server_clock(day):
    feed, prior, ledger = scenario(day)
    now = local(day, "05:52:00")
    merged, _ = carry_forward_prepared_offer(
        feed, [prior], ledger, now=local(day, "05:44:00"),
        offer_now=prepared_offer_clock(feed, now))
    clock = prepared_offer_clock(merged, now)
    manifest = build_confirmed_authority(merged, ledger, now=clock)
    assert manifest["betting_day"] == day and len(manifest["keys"]) == 1
    validate_authority(manifest, merged, now=prepared_offer_clock(merged, now))
    with pytest.raises(ValueError):
        validate_authority(manifest, merged, now=now)  # pre-fix server clock
    # D-1 authority is a different durable row and is never addressed here.
    assert build_confirmed_authority(merged, ledger, now=now)["betting_day"] == prev(day)


@pytest.mark.parametrize("day", DAYS)
def test_older_generation_cannot_replace_prepared_day(day):
    with pytest.raises(RuntimeError, match="refusing to overwrite"):
        assert_no_prepared_offer_regression(prev(day), {"betting_day": day})
    assert_no_prepared_offer_regression(day, {"betting_day": day})
    assert_no_prepared_offer_regression(day, {"betting_day": prev(day)})
    assert_no_prepared_offer_regression(day, None)


@pytest.mark.parametrize("day", DAYS)
def test_deadline_watchdog_sees_current_generation(day):
    feed, _, _ = scenario(day)
    now = local(day, "06:50:00")
    assert same_day(feed["generated_at"], now.astimezone(ZONE))
    served = visible_feed(feed, now=now)
    assert served["daily_offer_day"] == day and served["stale"] is False


def test_flag_off_snapshot_is_unchanged():
    feed, _, ledger = scenario("2026-12-02")
    legacy = {k: v for k, v in feed.items() if k != "prepared_offer_day"}
    now = local("2026-12-02", "07:10:00")
    assert build_daily_offer_snapshot(legacy, now=now) == build_daily_offer_snapshot(
        legacy, now=now, offer_day_now=None)
    assert "prepared_offer_day" not in build_daily_offer_snapshot(legacy, now=now)
    assert build_confirmed_daily_offer_snapshot(legacy, ledger, now=now) == \
        build_confirmed_daily_offer_snapshot(legacy, ledger, now=now, offer_day_now=None)


# --- Codex review #2035 follow-ups -------------------------------------------

def nxt(day, n=1):
    return (datetime.fromisoformat(day) + timedelta(days=n)).date().isoformat()


@pytest.mark.parametrize("day", DAYS)
def test_offer_clock_rejects_day_not_immediately_next_to_real_now(day):
    feed, _, _ = scenario(day)
    # D+2 marker with a valid-looking 05:44 generation while real now is D-1.
    far = {**feed, "prepared_offer_day": nxt(day),
           "generated_at": local(nxt(day), "05:44:00").isoformat()}
    now = local(day, "05:52:00")
    assert prepared_offer_clock(far, now) is now
    later = local(day, "06:30:00")
    assert prepared_offer_clock(far, later) is later
    # Real now in D-2's betting day: D is not the immediately next day.
    early = local(prev(day), "05:52:00")
    assert prepared_offer_clock(feed, early) is early
    # Future-dated generation relative to the real clock.
    future = {**feed, "generated_at": local(day, "05:58:00").isoformat()}
    probe = local(day, "05:45:00")
    assert prepared_offer_clock(future, probe) is probe
    # Window boundaries: 05:00:00 inclusive, 06:00:00 exclusive.
    edge = {**feed, "generated_at": local(day, "05:00:00").isoformat()}
    assert prepared_offer_clock(edge, local(day, "05:01:00")) == local(day, "06:00:00")
    late = {**feed, "generated_at": local(day, "06:00:00").isoformat()}
    probe = local(day, "05:59:00")
    assert prepared_offer_clock(late, probe) is probe


@pytest.mark.parametrize("day", DAYS)
def test_feed_and_telegram_reject_far_prepared_day(day):
    from tbt.services.feed import prepared_offer_fresh
    feed, _, ledger = scenario(day)
    gen = local(day, "05:44:00")
    assert prepared_offer_fresh(feed, day, gen, now=local(day, "05:50:00"))
    assert prepared_offer_fresh(feed, day, gen, now=local(day, "07:00:00"))
    assert not prepared_offer_fresh(feed, day, gen, now=local(prev(day), "05:50:00"))
    assert not prepared_offer_fresh(feed, day, gen, now=local(day, "05:30:00"))
    now = local(day, "05:52:00")
    snap = build_confirmed_daily_offer_snapshot(
        feed, ledger, now=now, offer_day_now=prepared_offer_clock(feed, now))
    with pytest.raises(RuntimeError, match="Wrong betting day"):
        tg.select_groups(snap, C, local(nxt(day), "06:20:00"))


@pytest.mark.parametrize("day", DAYS)
def test_readback_target_day_check(day):
    import verify_live_serving_readback as rb
    feed, _, _ = scenario(day)
    now = local(day, "05:52:00")
    assert rb.expected_target_day(feed, prev(day), now=now) == day
    with pytest.raises(ValueError):
        rb.expected_target_day({**feed, "prepared_offer_day": nxt(day),
                                "generated_at": local(nxt(day), "05:44:00").isoformat()},
                               prev(day), now=now)
    legacy = {k: v for k, v in feed.items() if k != "prepared_offer_day"}
    assert rb.expected_target_day(legacy, prev(day), now=now) == prev(day)
    with pytest.raises(ValueError):
        rb.expected_target_day({**legacy, "generated_at": local(prev(day), "05:44:00").isoformat()},
                               prev(day), now=now)
    with pytest.raises(ValueError, match="verifier clock"):
        rb.expected_target_day(feed, day, now=now)


@pytest.mark.parametrize("day", DAYS)
def test_flag_off_marker_does_not_move_confirm_clock(day, monkeypatch):
    import confirm_prediction_publication as confirm
    feed, _, _ = scenario(day)
    now = local(day, "05:52:00")
    monkeypatch.delenv("TBT_MORNING_EARLY_PUBLICATION", raising=False)
    assert not confirm.early_publication_enabled()
    monkeypatch.setenv("TBT_MORNING_EARLY_PUBLICATION", "true")
    assert confirm.early_publication_enabled()


@pytest.mark.parametrize("day", ["2026-12-02", "2027-07-02"])
def test_publish_predictions_early_path_direct(tmp_path, monkeypatch, match_factory, day):
    """Drive pipeline._publish_predictions at a frozen 05:44 for ON/OFF/absent."""
    import json
    from dataclasses import replace as dc_replace
    from types import SimpleNamespace
    import numpy as np
    import pipeline
    import prepare_feed
    from tbt.services.engine import predict

    clock = local(day, "05:44:00")

    class Frozen(datetime):
        @classmethod
        def now(cls, tz=None):
            return clock if tz is None else clock.astimezone(tz)

    outputs = {}
    for flag in ("true", "false", None):
        assets = {}

        class LocalRelease:
            def __init__(self, repo, tag, directory):
                self.repository, self.tag, self.directory = repo, tag, directory
                directory.mkdir(parents=True, exist_ok=True)

            def _asset_names(self):
                return set(assets)

            def download(self, **kwargs):
                for k, v in assets.items():
                    (self.directory / k).write_text(v)

            def upload_bundle(self, paths, before_upload=None, **kwargs):
                if before_upload:
                    before_upload()
                assets.update({p.name: p.read_text() for p in paths if p.suffix == ".json"})

        if flag is None:
            monkeypatch.delenv("TBT_MORNING_EARLY_PUBLICATION", raising=False)
        else:
            monkeypatch.setenv("TBT_MORNING_EARLY_PUBLICATION", flag)
        monkeypatch.setenv("MORNING_REFRESH", "true")
        monkeypatch.setenv("GH_TOKEN", "local-fixture")
        monkeypatch.setattr(pipeline, "datetime", Frozen)
        monkeypatch.setattr(pipeline, "ReleaseStore", LocalRelease, raising=False)
        monkeypatch.setattr(pipeline, "_remote_daily_offer_snapshot", lambda repo: None)
        monkeypatch.setattr(prepare_feed, "_read_confirmed_telegram_state",
                            lambda repo: {"schema": 1, "attempts": {}})
        model = SimpleNamespace(version="smoke",
                                predict_proba=lambda frame: np.full(len(frame), .7))
        fixture = dc_replace(match_factory("offer", "A", "B", None),
                             scheduled_at=local(day, "12:00:00"))
        predictions = predict(model, [], [fixture], clock)
        store = LocalRelease("local", "fixture", tmp_path / f"m-{flag}")
        pipeline._publish_predictions(store, [], predictions, [], model, {}, [fixture],
                                      morning_refresh=True)
        outputs[flag] = dict(assets)
    on_feed = json.loads(outputs["true"]["feed.json"])
    on_snap = json.loads(outputs["true"]["daily_offer_snapshot.json"])
    assert on_feed["prepared_offer_day"] == day
    assert on_snap["betting_day"] == day
    assert on_snap["generated_at"] == clock.astimezone(timezone.utc).isoformat()
    off_feed = json.loads(outputs["false"]["feed.json"])
    assert "prepared_offer_day" not in off_feed
    assert json.loads(outputs["false"]["daily_offer_snapshot.json"])["betting_day"] == prev(day)
    # Flag OFF is byte-identical to the flag being absent (pre-C-011 behaviour).
    assert outputs["false"] == outputs[None]

@pytest.mark.parametrize("day", DAYS)
def test_new_offer_confirmed_at_0545_after_selection_at_0601(day):
    from morning_clock import morning_selection_now
    from tbt.services.publication import confirm_market_publications

    now = local(day, "05:45:00")
    future = top("future", day, "12:00:00")
    early = top("early", day, "05:50:00")
    feed = {"schema": 1, "prepared_offer_day": day, "generated_at": now.isoformat(),
            "top_daily_picks": [early, future], "upcoming": [], "results": []}
    ledger = [{"event_id": card["event_id"], "scheduled_at": card["scheduled_at"],
               "market_publications": [publication_for(card, "top_daily", issued=False)]}
              for card in (early, future)]
    offer_now = prepared_offer_clock(feed, now)
    assert morning_selection_now(now) == local(day, "06:01:00")
    prepared, _ = carry_forward_prepared_offer(feed, [], ledger, now=now, offer_now=offer_now)
    assert prepared["top_daily_picks"] == [future]
    confirmed, count = confirm_market_publications(ledger, prepared, now)
    assert count == 1
    assert confirmed[1]["market_publications"][0]["issued_at"] == now.isoformat()
    snapshot = build_confirmed_daily_offer_snapshot(prepared, confirmed, now=now, offer_day_now=offer_now)
    assert snapshot["betting_day"] == day
    assert [r["event_id"] for r in snapshot["top_daily_picks"]] == ["future"]
