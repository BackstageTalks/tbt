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


def result(r, lead, *qs):
    return cr.receipt("digest", r, r["market_publications"][0], lead, qs, START + timedelta(hours=1))


@pytest.mark.parametrize("mins,lead,expected", [
    (10, 10, "t_minus_10"), (2, 2, "t_minus_2"), (11, 10, "last_known"),
    (1, 2, "missing"), (1, 0, "last_known"), (0, 0, "missing"), (-1, 0, "missing")])
def test_cutoffs(mins, lead, expected):
    r, q = fixture()
    q["captured_at"] = (START - timedelta(minutes=mins)).isoformat()
    obs = result(r, lead, q)
    assert obs["closing_quality"] == expected
    assert (obs["scheduled_proxy_clv_pct"] is None) == (expected == "missing")
    assert obs["clv_pct"] is None and obs["clock_basis"] == "scheduled_start_observation"


@pytest.mark.parametrize("bad", [dict(event_id="other"), dict(selection_id="b"),
                                 dict(home_id="c"), dict(provider_id=2), dict(odds=1)])
def test_no_wrong_contract(bad):
    row, q = fixture()
    q.update(bad)
    assert result(row, 2, q)["closing_odds"] is None


def test_conflict_and_latest():
    r, q = fixture()
    later = dict(q, odds=1.7)
    assert result(r, 2, q, later)["closing_quality"] == "ambiguous"
    later["captured_at"] = (START - timedelta(minutes=6)).isoformat()
    assert result(r, 2, later, q)["closing_odds"] == 1.7
    r["actual_start"] = (START - timedelta(minutes=6)).isoformat()
    assert result(r, 2, later, q)["closing_odds"] == 1.8


def test_plan_and_private_clock(monkeypatch):
    import odds_snapshot
    r, q = fixture()
    batches = cr.plan([r], START - timedelta(minutes=15))
    assert {k[1] for k in batches} == {10, 2}
    assert (START + timedelta(minutes=35), 0) in cr.plan([r], START + timedelta(minutes=30))
    monkeypatch.setattr(cr, "boards", lambda *_: ("sha", {"e": [q]}))
    monkeypatch.setattr(odds_snapshot, "remote_sha", lambda *_: type("R", (), {"returncode": 1}))
    paths = []
    def put(repo, path, raw):
        assert repo == "BackstageTalks/tbt-data"
        assert path.startswith("data/odds-snapshot/v1/clv/2026/12/12/101500-")
        assert json.loads(gzip.decompress(raw))["rows"][0]["issued_odds"] == 2.
        paths.append(path)
        return True
    monkeypatch.setattr(odds_snapshot, "put_new", put)
    for (due, lead), batch in batches.items():
        cr.capture(due, lead, batch, {})
    assert len(set(paths)) == 2
    r["market_publications"][0]["publication_status"] = "pending"
    assert not cr.plan([r], START)
