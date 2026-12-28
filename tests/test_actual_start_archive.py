"""Synthetic private worker readback -> immutable archive -> strict historical CLV."""
import copy
from datetime import datetime, timedelta, timezone
import gzip
import hashlib
import json
from pathlib import Path
import tempfile
import sys
import subprocess
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from tbt.services.actual_start_receipts import OVERFLOW, RETENTION, clean_map
from tbt.services.actual_start_archive import ArchiveEvidence, attest, envelope, canonical
from actual_start_archive import archive_path, archive_worker_response, load_pinned_archive, verify_private_destination
from issued_replay_evidence import commitment_digest, frozen_snapshot
from pulse_sk_clv import measure, verified_actual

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
    def test_worker_archive_fields_default_off_and_exact_readback(self):
        from tbt.services.actual_start_archive import worker_archive_fields, snapshot_reference
        previous={'updated_at':(T0-timedelta(hours=1)).isoformat(),'actual_start_receipts':{}}
        saved={'updated_at':T0.isoformat(),'actual_start_receipts':clean_map({'model-1':ITEM},T0),'private_rows':['never']}
        persisted=copy.deepcopy(saved); at=T0+timedelta(seconds=1)
        opts=dict(enabled=True)
        out=worker_archive_fields(previous,saved,persisted,at,**opts)
        self.assertEqual(set(out),{'actual_start_archive','actual_start_receipts'})
        self.assertEqual(envelope(out)['receipts'],persisted['actual_start_receipts'])
        self.assertEqual(out['actual_start_archive']['previous'],snapshot_reference(previous))
        self.assertIsNot(out['actual_start_receipts'],persisted['actual_start_receipts'])
        for flag in (False,'true'):
            self.assertEqual(worker_archive_fields(previous,saved,persisted,at,enabled=flag),{})
        bad={'actual_start_archive_unverified':True}
        for mutated in ({},{**persisted,'actual_start_receipts':{}},{**persisted,'updated_at':at.isoformat()}):
            self.assertEqual(worker_archive_fields(previous,saved,mutated,at,**opts),bad)
        for clock in (T0-timedelta(seconds=1),T0+timedelta(minutes=11)):
            self.assertEqual(worker_archive_fields(previous,saved,persisted,clock,**opts),bad)
        self.assertEqual(worker_archive_fields(saved,saved,persisted,at,**opts),bad)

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
        self.assertEqual(report["evidence_basis"],"immutable_actual_start_archive_identity_sidecar_required")
        self.assertEqual(report["measurement_status"],"NOT_MEASURED")
        self.assertEqual(report["groups"]["SETS"]["n"],0)
        self.assertEqual(report["exclusions"]["missing_independent_issued_identity_sidecar"],1)
        self.assertIsNone(verified_actual(row,pub,frozen_snapshot(row,pub),evidence,self.time()))
        # Detached snapshots can be edited while keeping the legacy 15-field
        # hash valid. Neither the unmodified nor modified proof can substitute
        # for the independently pinned prospective identity sidecar.
        for change in ({"season_id":"other-season"},{"tournament_id":"other-tournament"},
                       {"scheduled_at":"2026-12-24T11:30:00Z"},
                       {"players":{"player1":{"id":"other","name":"C"},"player2":ROW["player2"]}}):
            altered=copy.deepcopy(row);modified=altered["market_publications"][0]
            modified["prepared_snapshot"].update(change)
            modified["issued_snapshot"].update(change)
            self.assertIsNotNone(frozen_snapshot(altered,modified))
            result=measure([altered],quotes,self.time(),evidence)
            self.assertEqual(result["groups"]["SETS"]["n"],0)
            self.assertEqual(result["measurement_status"],"NOT_MEASURED")
            self.assertEqual(result["exclusions"]["missing_independent_issued_identity_sidecar"],1)
        self.assertEqual(measure([row],quotes,self.time(),{"model-1":ITEM})["groups"]["SETS"]["n"],0)
        from issued_identity_sidecar import archive_confirmed_new, IssuedIdentityEvidence
        from issued_identity_sidecar import digest
        pub["clv_confirmation_witness"]={"schema":1,"source":"deployed_card_prepared_reverified","issued_at":pub["issued_at"],"prepared_sha256":digest(pub["prepared_snapshot"])}
        from tbt.services.actual_start_receipts import aware
        blobs = {}
        def put(repo,path,raw):
            if path in blobs:return False
            blobs[path]=raw
            return True
        def sha(repo,path):
            raw=blobs[path]
            return SimpleNamespace(returncode=0,stdout=hashlib.sha1(b'blob '+str(len(raw)).encode()+b'\x00'+raw).hexdigest())
        opts=dict(confirmed_at=aware(pub['issued_at']),source_manifest_sha256='a'*64,ledger_readback=True,authority_readback=True,repository='BackstageTalks/tbt-data',check_private=lambda:True,put_new=put,remote_sha=sha)
        archive_confirmed_new([row],**opts)
        self.assertEqual(len(blobs),1)
        raw=next(iter(blobs.values()))
        sidecar=IssuedIdentityEvidence(raw,sha256=hashlib.sha256(raw).hexdigest(),private_commit='b'*40)
        positive=measure([row],quotes,self.time(),evidence,sidecar)
        self.assertEqual(positive['measurement_status'],'MEASURED')
        self.assertEqual(positive['groups']['SETS']['n'],1)
        self.assertAlmostEqual(positive['groups']['SETS']['mean_clv_pct'],10)
        archive_confirmed_new([row],**opts)
        self.assertEqual(len(blobs),1)
        for change in ({'season_id':'other-season'},{'tournament_id':'other-tournament'},{'scheduled_at':'2026-12-24T11:30:00Z'},{'players':{'player1':{'id':'other','name':'C'},'player2':ROW['player2']}}):
            altered=copy.deepcopy(row);modified=altered['market_publications'][0]
            modified['prepared_snapshot'].update(change);modified['issued_snapshot'].update(change)
            self.assertIsNotNone(frozen_snapshot(altered,modified))
            self.assertEqual(measure([altered],quotes,self.time(),evidence,sidecar)['groups']['SETS']['n'],0)
        with self.assertRaises(ValueError):
            IssuedIdentityEvidence(raw,sha256='c'*64,private_commit='b'*40)
        for bad in ({'repository':'example/public'},{'ledger_readback':False},{'authority_readback':False},{'check_private':lambda:False},{'remote_sha':lambda *a:SimpleNamespace(returncode=0,stdout='c'*40)}):
            with self.assertRaises(ValueError): archive_confirmed_new([row],**{**opts,**bad})
        archive_confirmed_new([row],**{**opts,'confirmed_at':aware(pub['issued_at'])+timedelta(minutes=1)})
        self.assertEqual(len(blobs),1)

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
    def test_private_destination_metadata_required_before_capacity_or_write(self):
        record=chain(hours=0)[0]
        response={"actual_start_archive":record["attestation"],"actual_start_receipts":record["receipts"]}
        events=[]
        def capacity():events.append("capacity")
        def put(*args):events.append("upload");raise AssertionError
        def read(*args):events.append("readback");raise AssertionError
        def invalid():
            events.append("metadata")
            return False
        with self.assertRaises(ValueError):
            archive_worker_response(response,put_new=put,remote_sha=read,check_private=invalid,capacity_check=capacity)
        self.assertEqual(events,["metadata"])
        events.clear()
        checks=iter((True,False))
        def changed():events.append("metadata");return next(checks)
        with self.assertRaises(ValueError):
            archive_worker_response(response,put_new=put,remote_sha=read,check_private=changed,capacity_check=capacity)
        self.assertEqual(events,["metadata","capacity","metadata"])
        base={"full_name":"BackstageTalks/tbt-data","private":True,"visibility":"private"}
        for update,expected in (({},True),({"private":False},False),({"visibility":"public"},False),
                                ({"visibility":"internal"},False),({"full_name":"unrelated/private"},False),
                                ({"private":1},False)):
            def run(args,**kwargs):
                self.assertEqual(args,["gh","api","repos/BackstageTalks/tbt-data"])
                self.assertTrue(kwargs["capture_output"]);self.assertTrue(kwargs["check"])
                return SimpleNamespace(returncode=0,stdout=json.dumps({**base,**update}))
            self.assertIs(verify_private_destination(run=run),expected)
        self.assertFalse(verify_private_destination(run=lambda *a,**k: SimpleNamespace(returncode=0,stdout="invalid")))
    def test_cli_errors_do_not_echo_private_arguments(self):
        root=Path(__file__).resolve().parents[1]/"scripts"
        private="SYNTHETIC_PRIVATE_PATH_DO_NOT_LOG"
        for name,option,static in (("actual_start_archive.py","--private-worker-response","Private actual-start archive unavailable"),
                                   ("pulse_sk_clv.py","--ledger","Pulse SK offline audit unavailable")):
            for args in (["--unknown-option",private],[option,private,"--unknown-option"],[private],[]):
                result=subprocess.run([sys.executable,str(root/name),*args],capture_output=True,text=True,timeout=10)
                self.assertNotEqual(result.returncode,0)
                self.assertNotIn(private,result.stdout+result.stderr)
                self.assertNotIn("Traceback",result.stdout+result.stderr)
                self.assertEqual(result.stdout,"")
                self.assertEqual(result.stderr.strip(),static)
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
        first=archive_worker_response(response,put_new=put,remote_sha=sha,check_private=lambda:True)
        again=archive_worker_response(response,put_new=put,remote_sha=sha,check_private=lambda:True)
        self.assertEqual(first,{"created":True,"readback_verified":True})
        self.assertEqual(again,{"created":False,"readback_verified":True})
        with self.assertRaises(ValueError):archive_worker_response(response,put_new=put,remote_sha=lambda *_:SimpleNamespace(returncode=0,stdout="wrong"),check_private=lambda:True)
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


class ProspectiveClv(unittest.TestCase):
    def setUp(self):
        from tbt.services.actual_start_receipts import row_identity
        from tbt.services.publication import prepare_market_publication_evidence, confirm_market_publications
        row = dict(copy.deepcopy(ROW), id="local-app-id", clv_native_identity=row_identity(ROW))
        self.assertNotIn("match_id", row)
        quote = dict(odds_source="pulse_sk", odds_bookmaker="Niké", odds_provider_event_id="1",
                     odds_scheduled_at=ROW["scheduled_at"], odds_market_id="total-sets",
                     captured_at="2026-12-24T09:00:00Z", price_status="priced_projection",
                     provider_id=99, market_line=2.5, selection_id="sets:over:2.5",
                     odds=2.2, model_version="v", market="sets")
        feed = dict(generated_at=quote["captured_at"], sg_picks=[{**row, **quote}])
        row["market_publications"] = [dict(quote, section="sets", publication_key="synthetic-key",
                                            publication_status="pending")]
        issued = T0 - timedelta(hours=2, minutes=2)
        prepared, n = prepare_market_publication_evidence([row], feed, issued - timedelta(minutes=1))
        self.assertEqual(n, 1)
        self.rows, n = confirm_market_publications(prepared, feed, issued, require_prepared=True)
        self.assertEqual(n, 1)
        self.pub = self.rows[0]["market_publications"][0]
        self.blobs = {}

        def sha(repo, path):
            raw = self.blobs[path]
            oid = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\x00" + raw).hexdigest()
            return SimpleNamespace(returncode=0, stdout=oid)

        self.options = dict(confirmed_at=issued, source_manifest_sha256="a"*64, ledger_readback=True,
                            authority_readback=True, repository="BackstageTalks/tbt-data",
                            check_private=lambda: True, put_new=lambda repo, path, raw: self.blobs.setdefault(path, raw),
                            remote_sha=sha)

    @patch.dict("os.environ", {"BLINQ_CLV_IDENTITY_REASONS": "1"})
    def test_incomplete_safe_codes(self):
        from issued_identity_sidecar import archive_confirmed_new
        for scope, field, code in [
            ("pub", "clv_confirmation_witness", "confirmation_witness"),
            ("pub", "publication_key", "publication_key"),
            ("pub", "issued_snapshot", "issued_snapshot"),
            ("proof", "season_id", "season_id"),
            ("proof", "scheduled_at", "scheduled_at"),
            ("proof", "tournament_id", "tournament_id"),
        ]:
            with self.subTest(field=field):
                rows = copy.deepcopy(self.rows)
                pub = rows[0]["market_publications"][0]
                if scope == "proof":
                    for key in ("issued_snapshot", "prepared_snapshot"):
                        pub[key].pop(field)
                else:
                    pub.pop(field)
                self.assertEqual(archive_confirmed_new(rows, **self.options),
                                 {"archived": 0, "incomplete": 1, "incomplete_reasons": {code: 1}})
                self.assertFalse(self.blobs)

    def test_reasons_default_off_and_identical_valid_bytes(self):
        from issued_identity_sidecar import archive_confirmed_new
        incomplete = copy.deepcopy(self.rows[0])
        incomplete["market_publications"][0].pop("clv_confirmation_witness")
        with patch.dict("os.environ", {}, clear=True):
            result = archive_confirmed_new([*self.rows, incomplete], **self.options)
            self.assertEqual(result, {"archived": 1, "incomplete": 1, "readback_verified": True})
            blobs = self.blobs.copy()
        self.blobs.clear()
        with patch.dict("os.environ", {"BLINQ_CLV_IDENTITY_REASONS": "1"}):
            result_on = archive_confirmed_new([*self.rows, incomplete], **self.options)
        self.assertEqual(self.blobs, blobs)
        self.assertEqual(result_on, {**result, "incomplete_reasons": {"confirmation_witness": 1}})

    def test_publication_to_strict_last_quote(self):
        from issued_identity_sidecar import archive_confirmed_new, IssuedIdentityEvidence
        report = archive_confirmed_new(self.rows, **self.options)
        self.assertTrue(report["readback_verified"])
        raw, = self.blobs.values()
        identity = IssuedIdentityEvidence(raw, sha256=hashlib.sha256(raw).hexdigest(), private_commit="b"*40)
        receipts = ArchiveEvidence(chain())
        now = T0 + timedelta(hours=170)

        def quote(clock, price, **changes):
            stamp = "2026-12-24T" + clock + ":00Z"
            event = dict(book="nike-sk", event_id="1", players=["A","B"], scheduled_at=ROW["scheduled_at"],
                         updated_at=stamp, prices=[["TOTAL_SETS","FULL_TIME","OVER",2.5,"",price],
                                                   ["TOTAL_SETS","FULL_TIME","UNDER",2.5,"",1.8]])
            event.update(changes)
            return (dict(schema=1, captured_at=stamp, sections={"sety":[event]},
                         price=["market","period","outcome","line","name","odds"]), stamp)

        def evaluate(*quotes):
            return measure(self.rows, quotes, now, receipts, identity)

        last = quote("11:59", 2.)
        result = evaluate(last, quote("11:00", 1.8))
        self.assertEqual(result["groups"]["SETS"]["n"], 1)
        self.assertAlmostEqual(result["groups"]["SETS"]["mean_clv_pct"], 10.)
        self.assertEqual(evaluate(quote("11:59", 2., players=["B","A"])), result)
        for bad in (quote("11:59", 2., players=["B","C"]), quote("11:59", 2., book="tipsport"),
                    quote("12:02", 2.), quote("11:59", 2., scheduled_at="2026-12-24T13:00:00Z")):
            with self.subTest(quote=bad):
                self.assertEqual(evaluate(bad)["measurement_status"], "NOT_MEASURED")
        self.pub["result"] = {"scheduled_at":"2026-12-24T13:00:00Z"}
        self.assertEqual(evaluate(last)["measurement_status"], "NOT_MEASURED")


if __name__=="__main__":unittest.main()
