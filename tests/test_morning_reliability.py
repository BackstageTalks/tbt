from datetime import datetime
import io
import json
from pathlib import Path
from unittest.mock import patch

import pytest
import morning_reliability as mr

ROOT = Path(__file__).resolve().parents[1]


def readback(day, **counts):
    visible = dict.fromkeys(("upcoming", *mr.PICKS), 0) | {"upcoming": 40} | counts
    return {"betting_day": day, "stale": False, "ready": True, "visible_counts": visible,
            "offer_authority_keys": {"top": ["t"] if visible["top_daily_picks"] else [],
                                     "value": ["v"] if visible["value_picks"] else []}}


@pytest.mark.parametrize("counts,fails,level", [
    ({"top_daily_picks": 1}, False, "notice"), ({"value_picks": 1}, False, "notice"),
    ({"prime_picks": 21, "ace_picks": 6}, False, "notice"),  # 2026-12-23: a false alarm
    ({}, True, "error"),  # all categories empty after bounded readbacks
    ({"upcoming": 0}, True, "error"),
])
def test_alarm_fails_run_only_without_offer(monkeypatch, capsys, counts, fails, level):
    monkeypatch.setattr(mr.time, "sleep", lambda _: None)
    monkeypatch.setenv("WORKER_TOKEN", "test")
    monkeypatch.setenv("PUBLIC_BASE", "https://example.invalid")
    def open_request(req, **kw):
        assert not req.data  # read-only: no outgoing message
        day = datetime.now(mr.ZONE).date().isoformat()
        return io.BytesIO(json.dumps(readback(day, **counts)).encode())
    monkeypatch.setattr(mr, "urlopen", open_request)
    if fails:
        with pytest.raises(SystemExit):
            mr.alarm()
    else:
        mr.alarm()
    assert capsys.readouterr().out.startswith(f"::{level} ")


def test_bad_feature_row_preserves_other_prediction(match_factory, monkeypatch):
    from tbt.services import engine
    class Model:
        version = "fixture"
        feature_names = ["elo_diff", "elo_probability", "data_depth"]
        def predict_proba(self, frame):
            return [.66] * len(frame)
    history = [match_factory("past","A","C","A",day=1)]
    good = match_factory("good","A","B",None,day=5)
    bad = match_factory("bad","X","Y",None,day=5)
    now = good.scheduled_at.replace(day=4)
    baseline = engine.predict(Model(), history, [good], now=now)
    original = engine.FeatureBuilder.snapshot
    def snapshot(builder, match):
        if match.match_id == bad.match_id:
            raise ValueError("fixture")
        return original(builder, match)
    monkeypatch.setattr(engine.FeatureBuilder, "snapshot", snapshot)
    quarantine = []
    assert engine.predict(Model(), history, [bad, good], now=now, quarantine=quarantine) == baseline
    assert quarantine == [dict(match_id=bad.match_id, stage="features", reason="ValueError")]


def test_retry_routes_to_cache_only_and_never_redispatches_paid_refresh():
    wrapper = (ROOT / ".github/workflows/morning-refresh.yml").read_text(encoding="utf-8")
    block = wrapper.split('if [[ "$attempt" == 2 ]]; then', 1)[1].split("else",1)[0]
    assert "mode=deploy-current" in block and "mode=refresh " not in block
    assert wrapper.count("dispatch_child 2") == 1
    assert 'wait_child "$first_child"' in wrapper and '"$GITHUB_RUN_ATTEMPT" == 1' in wrapper
    workflow = (ROOT / ".github/workflows/data.yml").read_text(encoding="utf-8")
    recovery = workflow.split('elif [[ "$MODE" == deploy-current ]]; then',1)[1].split("elif",1)[0].split("else\n",1)[0]
    assert "scripts/pipeline.py" not in recovery
    assert "No complete current-day cached offer" in workflow


def test_alarm_distinguishes_stale_unready_unknown_and_cross_market_authority():
    day = "2026-12-21"
    assert "čerstvý feed" in mr.alarm_reason(readback("2026-12-20", prime_picks=3), day)
    assert "čerstvý feed" in mr.alarm_reason(readback(day) | {"stale": True}, day)
    assert "pripravený" in mr.alarm_reason(readback(day) | {"ready": False}, day)
    assert mr.alarm_reason(readback(day, prime_picks=3), day) is None
    row = readback(day)
    row["visible_counts"]["top_daily_picks"] = False
    assert "neúplné" in mr.alarm_reason(row, day)
    row["visible_counts"]["top_daily_picks"] = 1
    row["offer_authority_keys"] = {"value": ["other"]}
    assert "potvrdenie" in mr.alarm_reason(row, day)


def test_each_visible_section_requires_its_own_confirmation():
    d = "2027-01-01"
    a = readback(d, top_daily_picks=1, value_picks=1)
    assert mr.alarm_reason(a, d) is None
    a["offer_authority_keys"]["value"] = []
    assert "potvrdenie" in mr.alarm_reason(a, d)


def test_delayed_publication_recovers_with_get_only(monkeypatch):
    day = datetime.now(mr.ZONE).date().isoformat()
    replies = [readback(day), readback(day, prime_picks=2)]
    def read(req, timeout):
        assert req.get_method() == "GET" and timeout == 15
        return io.BytesIO(json.dumps(replies.pop(0)).encode())
    monkeypatch.setenv("WORKER_TOKEN", "test")
    monkeypatch.setenv("PUBLIC_BASE", "https://example.invalid")
    with patch.object(mr, "urlopen", read), patch.object(mr.time, "sleep") as sleep:
        mr.alarm()
    sleep.assert_called_once_with(10)
    assert not replies


@pytest.mark.parametrize("status,attempts", [(403,1),(429,1),(503,3)])
def test_bounded_failures_do_not_disclose_details(status, attempts, monkeypatch, capsys):
    monkeypatch.setenv("WORKER_TOKEN", "test")
    monkeypatch.setenv("PUBLIC_BASE", "https://example.invalid")
    error = mr.HTTPError("url",status,"private-detail",{},None)
    with patch.object(mr, "urlopen", side_effect=error) as read, patch.object(mr.time, "sleep"):
        with pytest.raises(SystemExit):
            mr.alarm()
    assert read.call_count == attempts
    assert "private-detail" not in capsys.readouterr().out
