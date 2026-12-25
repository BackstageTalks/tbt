"""Synthetic private worker readback -> immutable archive -> strict historical CLV."""
import copy
from datetime import datetime, timedelta, timezone
import gzip
import hashlib
import json
from pathlib import Path
import tempfile
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from tbt.services.actual_start_receipts import OVERFLOW, RETENTION, clean_map
from tbt.services.actual_start_archive import ArchiveEvidence, attest, envelope, canonical
from actual_start_archive import archive_path, archive_worker_response, load_pinned_archive
from issued_replay_evidence import commitment_digest
from pulse_sk_clv import measure

T0 = datetime(2026, 12, 24, 12, 2, tzinfo=timezone.utc)
ROW = {"event_id":"model-1","player1":{"id":"a","name":"A"},"player2":{"id":"b","name":"B"},
       "tournament_id":"t9","season_id":"s26","scheduled_at":"2026-12-24T12:00:00Z"}
ITEM = {"event_id":"model-1","player1_id":"a","player2_id":"b","tournament_id":"t9","season_id":"s26",
        "scheduled_at":ROW["scheduled_at"],"actual_started_at":"2026-12-24T12:01:00Z",
        "observed_at":T0.isoformat(),"status":"verified_explicit","source":"tennis_api_pro"}


def chain(*, mutate=None, hours=169):
    previous, out, raw = {}, [], {ROW["event_id"]: ITEM}
    for i in range(hours+1):
        when = T0 + timedelta(hours=i)
        raw = clean_map(raw, when)
        if mutate:
            raw = mutate(i, when, raw)
        saved = {"updated_at":when.isoformat(), "actual_start_receipts":copy.deepcopy(raw)}
        meta = attest(previous,saved,copy.deepcopy(saved),when+timedelta(seconds=1))
        out.append(envelope({**saved,"actual_start_archive":meta,"member_rows":["MUST NOT ARCHIVE"]}))
        previous=saved
    return out


class Archive(unittest.TestCase):
    def time(self, hours=170):return T0+timedelta(hours=hours)
    def test_complete_archive_end_to_end(self):
        records=chain()
        evidence=ArchiveEvidence(records)
        self.assertEqual(evidence.verified(ROW,self.time()),clean_map({"model-1":ITEM},T0)["model-1"])
        # Frozen native identity and paired quote: no claim based on a raw
        # scalar or an aged-out runtime buffer.
        row=copy.deepcopy(ROW)
        pub={"section":"sets","market":"sets","selection_id":"sets:over:2.5","odds":2.2,
             "market_line":2.5,"publication_status":"published","publication_key":"test",
             "model_version":"v","issued_at":"2026-12-24T10:00:00Z"}
        proof={"schema":2,"source":"pre_deploy_feed","event_id":"model-1","section":"sets",
              "market":"sets","selection_id":"sets:over:2.5","model_version":"v","odds":2.2,
              "scheduled_at":ROW["scheduled_at"],"tournament_id":"t9","season_id":"s26",
              "feed_generated_at":"2026-12-24T09:00:00Z","prepared_at":"2026-12-24T09:59:00Z",
              "players":{"player1":ROW["player1"],"player2":ROW["player2"]},"betting":{"odds_source":"pulse_sk",
              "odds_bookmaker":"Niké","odds_provider_event_id":"1"}}
        proof["commitment_sha256"]=commitment_digest(row,pub)
        pub["prepared_snapshot"]=proof
        pub["issued_snapshot"]={**proof,"source":"pre_deploy_feed_confirmed","confirmed_at":pub["issued_at"]}
        row["market_publications"]=[pub]
        board={"schema":1,"captured_at":"2026-12-24T11:00:00Z","price":["market","period","outcome","line","name","odds"],
               "sections":{"sety":[{"book":"nike-sk","event_id":"1","players":["A","B"],
               "scheduled_at":ROW["scheduled_at"],"updated_at":"2026-12-24T10:59:00Z",
               "prices":[["TOTAL_SETS","FULL_TIME","OVER",2.5,"",2.],
                         ["TOTAL_SETS","FULL_TIME","UNDER",2.5,"",1.8]]}]}}
        quotes=[(board,"2026-12-24T11:03:00Z")]
        report=measure([row],quotes,self.time(),evidence)
        self.assertEqual(report["evidence_basis"],"immutable_actual_start_archive")
        self.assertEqual(report["groups"]["SETS"]["n"],1)
        self.assertEqual(measure([row],quotes,self.time(),{"model-1":ITEM})["groups"]["SETS"]["n"],0)
    def test_tombstone_and_overflow_exclude_historical_receipt(self):
        def tomb(i,when,raw):
            if i==12:raw["model-1"]={"event_id":"model-1","status":"conflict","conflicted_at":when.isoformat()}
            return raw
        def over(i,when,raw):
            if i==156:raw[OVERFLOW]={"status":"incomplete","observed_at":when.isoformat()}
            return raw
        for mutation in (tomb,over):
            self.assertIsNone(ArchiveEvidence(chain(mutate=mutation)).verified(ROW,self.time()))
    def test_missing_link_bad_readback_and_unfinished_window(self):
        records=chain()
        self.assertIsNone(ArchiveEvidence(records[:24]).verified(ROW,self.time()))
        with self.assertRaises(ValueError):ArchiveEvidence(records[:12]+records[13:])
        altered=copy.deepcopy(records[0]);altered["receipts"]["model-1"]["season_id"]="wrong"
        with self.assertRaises(ValueError):ArchiveEvidence([altered])
        saved={"updated_at":T0.isoformat(),"actual_start_receipts":{"model-1":ITEM}}
        with self.assertRaises(ValueError):attest({},saved,{**saved,"actual_start_receipts":{}},T0)
    def test_illegal_disappearance_and_backward_overflow(self):
        def lose(i,when,raw):
            if i==12:raw.pop("model-1",None)
            return raw
        with self.assertRaises(ValueError):ArchiveEvidence(chain(mutate=lose))
        def regress(i,when,raw):
            if i==10:raw[OVERFLOW]={"status":"incomplete","observed_at":when.isoformat()}
            if i==11:raw[OVERFLOW]={"status":"incomplete","observed_at":T0.isoformat()}
            return raw
        with self.assertRaises(ValueError):ArchiveEvidence(chain(mutate=regress))
    def test_gap_even_with_valid_predecessor_and_readback(self):
        records=chain(hours=1)
        first=records[0]
        prior={"updated_at":first["attestation"]["snapshot"]["updated_at"],"actual_start_receipts":first["receipts"]}
        later=T0+timedelta(hours=3)
        saved={"updated_at":later.isoformat(),"actual_start_receipts":clean_map(prior["actual_start_receipts"],later)}
        record=envelope({**saved,"actual_start_archive":attest(prior,saved,saved,later)})
        with self.assertRaises(ValueError):ArchiveEvidence([first,record])
        with self.assertRaises(ValueError):attest(prior,saved,saved,later+timedelta(minutes=11))
    def test_anchor_does_not_resurrect_old_observation(self):
        records=chain()
        anchored=ArchiveEvidence(records[6:],expected_predecessor=records[5]["attestation"]["snapshot"])
        self.assertIsNone(anchored.verified(ROW,self.time()))
    def test_private_immutable_writer_and_manifest_reader(self):
        records=chain()
        record=records[0]
        response={"actual_start_archive":record["attestation"],"actual_start_receipts":record["receipts"],"rollover_issued_rows":[{"private":"not exported"}]}
        writes={}
        def put(repo,path,raw):
            self.assertEqual(repo,"BackstageTalks/tbt-data")
            self.assertTrue(path.startswith("data/odds-snapshot/v1/clv/actual-start/v1/"))
            self.assertNotIn("rollover_issued_rows",json.loads(gzip.decompress(raw)))
            if path in writes:return False
            writes[path]=raw;return True
        def sha(repo,path):
            raw=writes[path]
            return SimpleNamespace(returncode=0,stdout=hashlib.sha1(f"blob {len(raw)}\0".encode()+raw).hexdigest())
        first=archive_worker_response(response,put_new=put,remote_sha=sha)
        again=archive_worker_response(response,put_new=put,remote_sha=sha)
        self.assertEqual(first,{"created":True,"readback_verified":True})
        self.assertEqual(again,{"created":False,"readback_verified":True})
        with self.assertRaises(ValueError):archive_worker_response(response,put_new=put,remote_sha=lambda *_:SimpleNamespace(returncode=0,stdout="wrong"))
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);items=[]
            for n,rec in enumerate(records):
                raw=gzip.compress(canonical(rec),mtime=0);file=root/f"{n}.gz";file.write_bytes(raw)
                items.append({"file":file.name,"archive_path":archive_path(rec),"sha256":hashlib.sha256(raw).hexdigest(),
                              "git_blob_sha":hashlib.sha1(f"blob {len(raw)}\0".encode()+raw).hexdigest()})
            commit="a"*40
            manifest=root/"manifest.json"
            manifest.write_bytes(canonical({"schema":1,"repository":"BackstageTalks/tbt-data","commit_sha":commit,"records":items}))
            pin=hashlib.sha256(manifest.read_bytes()).hexdigest()
            evidence=load_pinned_archive(manifest,manifest_sha256=pin,private_commit=commit)
            self.assertEqual(evidence.verified(ROW,self.time()),clean_map({"model-1":ITEM},T0)["model-1"])
            with self.assertRaises(ValueError):load_pinned_archive(manifest,manifest_sha256="b"*64,private_commit=commit)
            (root/"0.gz").write_bytes(b"bad")
            with self.assertRaises(ValueError):load_pinned_archive(manifest,manifest_sha256=pin,private_commit=commit)


if __name__=="__main__":unittest.main()
