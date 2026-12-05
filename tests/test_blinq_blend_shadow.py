"""Synthetic tests; no external data, network, or production writes."""
from copy import deepcopy
from datetime import date, datetime, timezone
import hashlib
import json
import math

import pytest

from scripts import blinq_blend_shadow as s

NOW = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
DAY = date(2026, 12, 1)


def config():
    return s.read(s.CONFIG)[0]


def example():
    cap = "2026-12-01T04:30:00Z"
    issued = "2026-12-01T04:45:00Z"
    start = "2026-12-01T08:00:00Z"
    p1, p2 = {"id": "11"}, {"id": "22"}
    fair = (1/1.6)/(1/1.6+1/2.5)
    pub = {"publication_key": "synthetic-publication", "section": "top_daily",
           "market": "match_winner", "selection_id": "11", "betting_day": DAY.isoformat(),
           "publication_status": "published", "issued_at": issued, "model_probability": .7,
           "odds": 1.6, "provider_id": 1, "fair_implied_probability": fair,
           "result": {"correct": True, "status": "hit", "settled_at": "2026-12-01T10:00:00Z"},
           "issued_snapshot": {"schema": 2, "source": "pre_deploy_feed_confirmed",
              "event_id": "123", "section": "top_daily", "market": "match_winner",
              "selection_id": "11", "confirmed_at": issued, "scheduled_at": start,
              "provider_id": 1, "odds": 1.6, "model_probability": .7,
              "model_version": "synthetic-champion", "market_captured_at": cap,
              "players": {"player1": p1, "player2": p2},
              "two_way_match_winner": {"player1_odds": 1.6, "player2_odds": 2.5,
                                        "provider_id": 1, "captured_at": cap}}}
    return {"event_id": "123", "match_id": "m123", "competition": "challenger",
            "player1": p1, "player2": p2, "model_version": "synthetic-champion",
            "scheduled_at": start, "market_publications": [pub]}


def build(rows, starts=None):
    return s.report(rows, config(), DAY, DAY, NOW, {}, starts)


def test_fixed_coefficients_and_no_vig():
    r = build([example()])
    o = r["observations"][0]
    q = (1/1.6)/(1/1.6+1/2.5)
    z = .26*math.log(.7/.3)+1.01*math.log(q/(1-q))-.09
    assert o["market"] == pytest.approx(q)
    assert o["blend"] == pytest.approx(1/(1+math.exp(-z)))
    assert o["timing_basis"] == "frozen_scheduled_start_only"
    assert o["tour"] == "Challenger"


@pytest.mark.parametrize("kind", ["future_quote", "start_equal", "unconfirmed", "wrong_source",
                                 "wrong_selection", "wrong_probability", "missing_market"])
def test_bad_provenance_never_blends(kind):
    r = example()
    p = r["market_publications"][0]
    snap = p["issued_snapshot"]
    if kind == "future_quote":
        snap["market_captured_at"] = snap["two_way_match_winner"]["captured_at"] = "2026-12-01T04:46:00Z"
    elif kind == "start_equal":
        r["scheduled_at"] = snap["scheduled_at"] = p["issued_at"]
    elif kind == "unconfirmed":
        snap["confirmed_at"] = None
    elif kind == "wrong_source":
        snap["two_way_match_winner"]["provider_id"] = 2
    elif kind == "wrong_selection":
        snap["selection_id"] = "22"
    elif kind == "wrong_probability":
        snap["model_probability"] = .9
    elif kind == "missing_market":
        del snap["two_way_match_winner"]["player2_odds"]
    assert build([r])["observations"] == []


def test_actual_start_veto_and_verified_basis():
    starts = {"schema": 1, "updated_at": NOW.isoformat(), "statuses": {
        "123": {"provider_home_id": "11", "provider_away_id": "22",
                "actual_started_at": "2026-12-01T04:44:00Z", "checked_at": NOW.isoformat()}}}
    assert build([example()], starts)["observations"] == []
    starts["statuses"]["123"]["actual_started_at"] = "2026-12-01T07:55:00Z"
    assert build([example()], starts)["observations"][0]["timing_basis"] == "actual_start_verified"
    starts["statuses"]["123"]["provider_home_id"] = "99"
    assert build([example()], starts)["observations"] == []


def test_pending_and_future_settlement_not_scored():
    r = example()
    p = r["market_publications"][0]
    p["result"] = None
    assert build([r])["observations"][0]["y"] is None
    p["result"] = {"correct": True, "settled_at": "2026-12-05T10:00:00Z"}
    assert build([r])["observations"][0]["y"] is None


def test_determinism_dedup_and_earliest_fail_closed():
    r = example()
    assert build([r, deepcopy(r)]) == build([deepcopy(r), r])
    assert len(build([r, deepcopy(r)])["observations"]) == 1
    later = deepcopy(r)
    p = later["market_publications"][0]
    p["publication_key"] = "later"
    p["issued_at"] = p["issued_snapshot"]["confirmed_at"] = "2026-12-01T05:00:00Z"
    del r["market_publications"][0]["issued_snapshot"]["two_way_match_winner"]
    assert build([later, r])["observations"] == []


def test_paired_metrics_and_small_sample():
    rows = [{"champion": .7, "market": .6, "blend": .65, "y": 1} for _ in range(50)]
    m = s.metrics(rows, config())
    assert m["champion"]["brier"] == pytest.approx(.09)
    assert m["market"]["log_loss"] == pytest.approx(-math.log(.6))
    assert m["blend"]["ece_10_equal_width"] == pytest.approx(.35)
    assert s.metrics(rows[:-1], config())["status"] == "INSUFFICIENT_SAMPLE"


def test_private_manifest_bound_output(tmp_path, capsys):
    ledger, manifest, out = (tmp_path / n for n in ("ledger.json", "manifest.json", "private.json"))
    raw = json.dumps([example()]).encode()
    ledger.write_bytes(raw)
    manifest.write_text(json.dumps({"files":{"ledger.json":{"sha256":hashlib.sha256(raw).hexdigest(),"bytes":len(raw)}}}))
    args = ["--ledger", str(ledger), "--manifest", str(manifest), "--out", str(out),
            "--since", DAY.isoformat(), "--until", DAY.isoformat(), "--as-of", NOW.isoformat()]
    assert s.main(args) == 0
    assert capsys.readouterr().out == ""
    data = json.loads(out.read_bytes())
    assert data["private"] is True and len(data["observations"]) == 1
    assert "synthetic-publication" not in out.read_text()
    with pytest.raises(SystemExit):
        s.main(args)
    ledger.write_text("[]")
    with pytest.raises(ValueError, match="manifest mismatch"):
        s.checked_ledger(ledger, manifest)


def test_publication_key_collision_across_events_rejected():
    a, b = example(), example()
    b["event_id"], b["match_id"] = "999", "m999"
    b["market_publications"][0]["issued_snapshot"]["event_id"] = "999"
    result = build([a, b])
    assert result["observations"] == []
    assert result["counts"]["conflicting_publication_key"] == 2


def test_earliest_is_global_not_only_selected_day():
    older, later = example(), example()
    p = older["market_publications"][0]
    p["betting_day"] = "2026-11-30"
    p["issued_at"] = p["issued_snapshot"]["confirmed_at"] = "2026-11-30T12:00:00Z"
    p["publication_key"] = "earlier"
    result = build([older, later])
    assert result["observations"] == []
    assert result["counts"]["earlier_outside_window"] == 1
