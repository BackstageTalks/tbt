import json
import gzip
from datetime import datetime, timedelta, timezone

import pytest
import closing_receipts as cr

START = datetime(2026, 12, 12, 10, 15, tzinfo=timezone.utc)


def fixture():
    x = dict(publication_key="key", issued_at=(START - timedelta(hours=2)).isoformat(),
             publication_status="published", market="match_winner", section="value",
             odds=2., provider_id=1, selection_id="a", odds_source="primary")
    row = dict(event_id="e", scheduled_at=START.isoformat(), player1=dict(id="a", name="A"),
               player2=dict(id="b", name="B"), market_publications=[x])
    q = dict(provider="rapidapi", provider_id=1, event_id="e", home_id="a", away_id="b",
             selection_id="a", market="h2h", odds=1.8, scheduled_at=START.isoformat(),
             captured_at=(START - timedelta(minutes=7)).isoformat())
    return row, q


def report(*rows):
    return dict(slot=START.replace(minute=0).isoformat(), rows=rows)


@pytest.mark.parametrize("mins,ok", [(10, True), (5, True), (4, False), (11, False), (0, False)])
def test_receipt_window(mins, ok):
    row, q = fixture()
    q["captured_at"] = (START - timedelta(minutes=mins)).isoformat()
    result, = cr.receipts([row], report(q))
    assert result["issued_odds"] == 2.
    assert (result["clv_pct"] is not None) == ok
    if ok:
        assert result["clv_pct"] == pytest.approx(100 / 9)


@pytest.mark.parametrize("bad", [dict(event_id="other"), dict(selection_id="b"),
                                 dict(home_id="c"), dict(provider_id=2), dict(odds=1)])
def test_no_wrong_contract(bad):
    row, q = fixture()
    q.update(bad)
    assert cr.receipts([row], report(q))[0]["closing_odds"] is None


def test_conflict_and_latest():
    r, q = fixture()
    later = dict(q, odds=1.7)
    assert cr.receipts([r], report(q, later))[0]["status"] == "ambiguous"
    later["captured_at"] = (START - timedelta(minutes=6)).isoformat()
    assert cr.receipts([r], report(later, q))[0]["closing_odds"] == 1.7
    r["market_publications"][0]["publication_status"] = "pending"
    assert not cr.receipts([r], report(q))


def test_create_only_private(monkeypatch):
    import odds_snapshot
    r, q = fixture()
    monkeypatch.setattr(cr, "confirmed_offer", lambda: [r])
    def put(repo, path, raw):
        assert repo == "BackstageTalks/tbt-data"
        assert path == "data/odds-snapshot/v1/clv/2026/12/12/1000.json.gz"
        assert json.loads(gzip.decompress(raw))["rows"][0]["closing_odds"] == 1.8
        return True
    monkeypatch.setattr(odds_snapshot, "locked_put", put)
    cr.append(report(q), "data/odds-snapshot/v1/2026/12/12/1000")
