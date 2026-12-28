"""Natural collection caller test: synthetic stored bytes, real A2 readers."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import base64
import gzip
import json

import pytest
import pulse_sk_offer as collector
import sk_lag_live as live
from tennis_state import ROOT, blob_sha

NOW = datetime(2026, 12, 28, 12, tzinfo=timezone.utc)
START = NOW + timedelta(hours=2)
AT = NOW - timedelta(minutes=2)
PIN = "a" * 40
NAME1, NAME2 = "Synthetic Alpha", "Synthetic Beta"
FOLDER = "research/propline-odds-snapshots/2026-12-28"
FOREIGN = FOLDER + "/11-123-1.json.gz"


def raw(obj):
    return gzip.compress(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode(), mtime=0)


class State:
    def __init__(self):
        self.data = {}
        self.files = {}
        self.blobs = {}
        self.writes = []
        self.reads = []
        self.assets = {}
        self.skip_foreign = False
        self.skip_feed = False
        self.corrupt_feed = False
        self.skip_archive = False
        self.put(FOREIGN, raw({
            "schema": 1, "events": {"foreign": {
                "home_team": NAME1, "away_team": NAME2,
                "commence_time": START.isoformat()}},
            "snapshots": [{"ok": True, "at": AT.isoformat(),
                           "requested_at": (AT-timedelta(seconds=1)).isoformat()}],
            "base": [["foreign", b, "h2h", n, None, odds, AT.isoformat()]
                     for b in ("pinnacle", "bet365", "unibet")
                     for n, odds in ((NAME1, 1.6), (NAME2, 2.4))],
            "changes": [],
        }))
        feed = json.dumps({"schema": 1, "ready": True, "generated_at": NOW.isoformat(),
            "upcoming": [{"event_id": "native", "scheduled_at": START.isoformat(),
                          "tour": "ATP", "player1":{"id":"a", "name":NAME1},
                          "player2":{"id":"b", "name":NAME2}}]}).encode()
        manifest = json.dumps({"schema": 1, "files": {"feed.json": {
            "bytes": len(feed), "sha256": sha256(feed).hexdigest()}}}).encode()
        self.assets = {1: feed, 2: manifest}

    def put(self, path, body):
        oid = blob_sha(body)
        self.files[path] = oid
        self.blobs[oid] = body

    def save(self):
        pass

    def archive(self, name, board):
        if self.skip_archive:
            raise OSError("synthetic archive failure")
        self.put(f"{ROOT}/{name}.json.gz", raw(board))

    def _put(self, path, body, message, sha=None):
        assert sha is None and path.startswith("/contents/research/sk_lag_v1/signals/")
        assert path.removeprefix("/contents/") not in self.files
        self.writes.append(path)
        self.put(path.removeprefix("/contents/"), body)

    def reader(self, asset, size):
        if self.corrupt_feed:
            return b"corrupt"
        return self.assets[asset]

    def api(self, method, path):
        assert method == "GET"
        self.reads.append(path)
        if path == "":
            return 200, {"private": True, "visibility":"private", "full_name":"BackstageTalks/tbt-data", "default_branch":"main"}
        if path == "/commits/main":
            return 200, {"sha":PIN}
        if path.startswith("/git/blobs/"):
            oid = path.split("/")[-1]; b = self.blobs[oid]
            return 200, {"sha":oid,"encoding":"base64","size":len(b),"content":base64.b64encode(b).decode()}
        if path == "/releases/tags/tbt-predictions-v1":
            return 200, {"tag_name":"tbt-predictions-v1","assets":[
                {"id":i,"name":n,"size":len(self.assets[i]),"digest":"sha256:"+sha256(self.assets[i]).hexdigest(),"state":"uploaded"}
                for i,n in ((1,"feed.json"),(2,"_tbt_bundle_manifest.json"))
                if not self.skip_feed]}
        requested = path.removeprefix("/contents/").split("?")[0]
        if requested == FOLDER:
            if self.skip_foreign:
                return 404, {}
            return 200,[{"name":FOREIGN.split("/")[-1],"type":"file","path":FOREIGN,"sha":self.files[FOREIGN]}]
        if requested not in self.files:
            return 404, {}
        return 200,{"path":requested,"type":"file","sha":self.files[requested]}


def collect(state, monkeypatch, *, enabled=True):
    monkeypatch.setenv("BLINQ_SK_LAG_V1_ENABLED", "true" if enabled else "false")
    actual_hook = live.after_archive
    monkeypatch.setattr(live, "after_archive",
        lambda s,n,b,clock: actual_hook(s,n,b,clock=clock,reader=state.reader))
    calls = []
    def get(book, page, key):
        calls.append(book)
        return {"hasNextPage":False,"events":[{
            "eventId":"sk", "home":NAME1,"away":NAME2,"startTime":START.isoformat(),
            "live":False,"updatedAt":NOW.isoformat(),
            "markets":[{"canonicalMarket":"MATCH_RESULT","period":"FULL_TIME",
              "isActive":True,"suspended":False,"marketId":"mw",
              "selections":[{"canonicalOutcome":s,"line":None,"odds":o,"isActive":True,"suspended":False}
                            for s,o in (("HOME",1.8),("AWAY",2.1))]}]
        }] if book=="nike-sk" else []}
    answer = collector.collect(state,NOW,get,pause=lambda _:None,key="synthetic",clock=lambda:NOW)
    assert len(calls)==answer["calls"]==3
    return answer


def test_actual_collect_off_avoids_any_shadow_reads(monkeypatch):
    s=State()
    result=collect(s,monkeypatch,enabled=False)
    assert "sk_lag_shadow" not in result and s.reads==[] and s.writes==[]


def test_actual_collect_persisted_signal_and_repeat_create_only(monkeypatch):
    pytest.importorskip("closing_archives")
    s=State()
    result=collect(s,monkeypatch)
    assert result["sk_lag_shadow"]=={"status":"ok","candidate_matches":1,"primary":1,"added":1}
    once=s.writes[:]
    # Restore wrapper (the nested one must never call previous test closure).
    monkeypatch.undo()
    result=collect(s,monkeypatch)
    assert result["sk_lag_shadow"]["added"]==0 and once==s.writes


@pytest.mark.parametrize("failure,reason", [
    ("skip_foreign","foreign_archive_missing"), ("skip_feed","prediction_feed_missing"),
    ("corrupt_feed","prediction_feed_checksum"),
])
def test_actual_collect_holds_without_evidence(monkeypatch,failure,reason):
    pytest.importorskip("closing_archives")
    s=State();setattr(s,failure,True)
    result=collect(s,monkeypatch)
    assert result["sk_lag_shadow"]=={"status":"hold","reason":reason,"added":0}
    assert s.writes==[]


def test_failed_original_archive_does_not_invoke_hook(monkeypatch):
    s=State();s.skip_archive=True
    result=collect(s,monkeypatch)
    assert result["archive"]=="OSError" and "sk_lag_shadow" not in result
    assert s.writes==[] and s.reads==[]
