import base64, hashlib, json, unittest
from scripts import blinq_guardian_archive as a

def fixture():
    return {"schema":1,"as_of":"2026-12-27T12:00:00+00:00","promotion_allowed":False,
            "degradation_alert_allowed":False,"strict":{"status":"NOT_MEASURED"},
            "strict_clv":{"status":"NOT_MEASURED"},"input_digests":{"ledger_sha256":"a"*64,"manifest_sha256":"b"*64}}

class Fake:
    def __init__(self): self.raw=None; self.writes=0; self.private=True; self.ambiguous=False; self.bad_sha=False
    def __call__(self,suffix="",*,body=None,missing=False):
        if not suffix: return {"full_name":a.REPO,"private":self.private,"visibility":"private" if self.private else "public","default_branch":"main"}
        path=suffix.split("?")[0].removeprefix("/contents/")
        if body is not None:
            self.writes+=1
            d=json.loads(body)
            assert "sha" not in d and d["branch"]=="main"
            self.raw=base64.b64decode(d["content"])
            if self.ambiguous: raise ValueError("ambiguous response")
            return {}
        if self.raw is None:return None
        return {"type":"file","path":path,"encoding":"base64","size":len(self.raw),"content":base64.b64encode(self.raw).decode(),"sha": "x" if self.bad_sha else hashlib.sha1(b"blob "+str(len(self.raw)).encode()+b"\0"+self.raw).hexdigest()}

def save(f,r=None):
    return a.persist(r or fixture(),run_id="123",attempt="1",source_sha="c"*40,call=f)

class TestArchive(unittest.TestCase):
    def test_create_and_exact_replay(self):
        f=Fake();self.assertTrue(save(f));self.assertTrue(save(f));self.assertEqual(f.writes,1)
        self.assertEqual(json.loads(f.raw)["run"]["source_sha"],"c"*40)
    def test_public_no_write(self):
        f=Fake();f.private=False
        with self.assertRaises(ValueError):save(f)
        self.assertEqual(f.writes,0)
    def test_wrong_blob(self):
        f=Fake();f.bad_sha=True
        with self.assertRaises(ValueError):save(f)
        self.assertEqual(f.writes,1)
    def test_no_overwrite(self):
        f=Fake();save(f);r=fixture();r["as_of"]="2026-12-27T13:00:00+00:00"
        with self.assertRaises(ValueError):save(f,r)
        self.assertEqual(f.writes,1)
    def test_ambiguous_verified_no_retry(self):
        f=Fake();f.ambiguous=True;self.assertTrue(save(f));self.assertEqual(f.writes,1)
    def test_invalid_identity(self):
        f=Fake()
        with self.assertRaises(ValueError):a.persist(fixture(),run_id="../123",attempt="1",source_sha="c"*40,call=f)
        self.assertEqual(f.writes,0)
    def test_invalid_digest(self):
        f=Fake();r=fixture();r["input_digests"]["ledger_sha256"]="bad"
        with self.assertRaises(ValueError):save(f,r)
        self.assertEqual(f.writes,0)
