from datetime import timedelta
import gzip
import json
from unittest.mock import patch

from test_odds_snapshot import FakeRapid, NOW, market
import odds_snapshot as osnap
from timed_odds import serve, targets


def test_confirmed_targets_use_real_receipts_inside_original_cap():
    client = FakeRapid()
    start = NOW + timedelta(minutes=25)
    client.events[0]["startTimestamp"] = int(start.timestamp())
    pub = dict(publication_status="published", section="value", market="match_winner", provider_id=1,
               issued_at=(NOW - timedelta(hours=1)).isoformat(), selection_id="2", odds=1.95)
    row = dict(event_id="1", player1=dict(id="2"), player2=dict(id="3"),
               scheduled_at=start.isoformat(), market_publications=[pub, pub])
    pending = []
    report = osnap.collect_rapid(NOW, client, lambda: NOW, offer=[row], pending=pending)
    assert report["error"] is None
    assert len(pending) == 2 and client.request_count == osnap.MAX_RAPID_CALLS - 2
    tick = [NOW]
    files = {}

    def fetch(eid, provider, force):
        assert force and provider == 1 and eid == "1"
        client.hit()
        return dict(eventId=eid, markets=[market()]), tick[0] + timedelta(seconds=2)

    client.event_odds_observed = fetch

    def write(repo, name, data):
        assert name not in files
        files[name] = json.loads(gzip.decompress(data))
        return True

    with patch.object(osnap, "put_new", write), patch.object(osnap, "require_archive_capacity") as check:
        serve(NOW, pending, client, "test", "private", clock=lambda: tick[0],
              sleep=lambda sec: tick.__setitem__(0, tick[0] + timedelta(seconds=sec)))
    assert client.request_count == osnap.MAX_RAPID_CALLS
    assert check.call_count == len(files) == 2
    from closing_receipts import receipt
    quotes = [q for f in files.values() for q in f["rows"]]
    for lead in (2, 10):
        obs = receipt("key", row, pub, lead, quotes, start)
        assert obs["closing_quality"] == f"t_minus_{lead}"
    identities = {"1": pending[0][1]}
    assert not targets([dict(row, player1={"id": "wrong"})], identities, NOW, NOW)
    assert not targets([row], identities, NOW, start)
    for field in (dict(odds=None), dict(publication_status="pending"), dict(provider_id=2)):
        assert not targets([dict(row, market_publications=[dict(pub, **field)])], identities, NOW, NOW)


def test_late_or_cached_observation_cannot_be_fresh():
    client = FakeRapid()
    ident = ("1", NOW + timedelta(minutes=10), "2", "3", "A", "B")
    for offset in (-1, 46):
        client.event_odds_observed = lambda *a, **k: (
            dict(eventId="1", markets=[market()]), NOW + timedelta(seconds=offset))
        with patch.object(osnap, "put_new") as put, patch.object(osnap, "require_archive_capacity"):
            serve(NOW, [(NOW, ident)], client, "test", "private", clock=lambda: NOW, sleep=lambda _: None)
            put.assert_not_called()


def test_depleted_quota_during_wait_prevents_paid_detail():
    import pytest
    client = FakeRapid()
    with (patch.object(osnap, "require_archive_capacity", side_effect=RuntimeError("low")),
          patch.object(osnap, "put_new") as put, pytest.raises(RuntimeError, match="low")):
        serve(NOW, [(NOW, ("1",))], client, "test", "private", clock=lambda: NOW, sleep=lambda _: None)
    assert client.request_count == 0
    put.assert_not_called()
