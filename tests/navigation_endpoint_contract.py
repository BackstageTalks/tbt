"""Offline-only AST tests of exact extracted endpoint and public projection."""
import ast
import sys
import types
from pathlib import Path
from unittest import TestCase, main

root=Path("api")
def function(file,name,env):
    tree=ast.parse(file.read_text())
    fn=next(item for item in tree.body if isinstance(item,ast.FunctionDef) and item.name==name)
    fn.decorator_list=[]
    exec(compile(ast.Module(body=[fn],type_ignores=[]),str(file),"exec"),env)
    return env[name]

storage_file=root/"account_storage.py"
# Authorization branch is tested with a normalized request stub. Exact storage
# schema and CAS behavior are covered independently in test_navigation_storage.
class Conflict(ValueError):
    def __init__(self,current):self.current=current
class Unavailable(RuntimeError):pass
class Req:
    def __init__(self,payload):self.payload=payload
    def get_json(self):return self.payload
user={"id":"synthetic-a","email_verified":True}
calls=[]
current_pref={"version":1,"revision":1,"reset":False,"order":["tt"],"hidden":[]}
class Harness:
    def __init__(self):
        self.user=dict(user);self.suspended=False;self.provider="firebase";self.conflict=False;self.saved=[]
    def normalize(self,payload):
        if "navigation_preferences" in payload:
            if set(payload)!={"navigation_preferences"}:raise ValueError("isolated")
            return payload
        return {"display_name":payload.get("display_name","")}
    def save(self,uid,payload):
        self.saved.append((uid,payload))
        if self.conflict:raise Conflict(current_pref)
        return {"navigation_preferences":current_pref}
    def firebase(self,*args):
        calls.append(args);return self.user
    def endpoint(self):
        env={"_verified_user":lambda req:self.user,"is_suspended":lambda user:self.suspended,
            "auth_provider":lambda cfg:self.provider,"settings":object(),"response":lambda body,status=200:(status,body),
            "normalize_profile_update":self.normalize,"save_profile_metadata":self.save,
            "update_firebase_profile":self.firebase,"NavigationPreferenceConflict":Conflict,
            "AuthUnavailable":Unavailable,"AdminStorageUnavailable":Unavailable,
            "public_account":lambda user,**kw:{"id":user["id"],**({"navigation_preferences":kw["profile"]["navigation_preferences"]} if kw.get("include_navigation") else {})}}
        return function(root/"function_app.py","auth_profile",env)
class TestNavEndpoint(TestCase):
    def setUp(self):calls.clear();self.h=Harness();self.payload={"navigation_preferences":{"version":1,"expected_revision":0,"reset":False,"order":["tt"],"hidden":[]}}
    def test_self_verified_only(self):
        ep=self.h.endpoint();status,body=ep(Req(self.payload))
        self.assertEqual(status,200);self.assertEqual(body["id"],"synthetic-a")
        self.assertEqual(body["navigation_preferences"],current_pref)
        self.assertEqual(self.h.saved,[("synthetic-a",self.payload)])
        self.assertEqual(calls,[]) # no Firebase identity/claim write
    def test_unauthorized_suspended_unverified(self):
        ep=self.h.endpoint();self.h.user=None;self.assertEqual(ep(Req(self.payload))[0],401)
        self.h.user=dict(user);self.h.suspended=True;self.assertEqual(ep(Req(self.payload))[0],403)
        self.h.suspended=False;self.h.user["email_verified"]=False;self.assertEqual(ep(Req(self.payload))[0],403)
        self.assertEqual(self.h.saved,[]);self.assertEqual(calls,[])
    def test_conflict_self_only(self):
        self.h.conflict=True;status,body=self.h.endpoint()(Req(self.payload))
        self.assertEqual(status,409);self.assertEqual(body["account_id"],"synthetic-a")
        self.assertEqual(body["navigation_preferences"],current_pref);self.assertEqual(calls,[])
    def test_mixed_field_rejected_legacy_unchanged(self):
        ep=self.h.endpoint();self.assertEqual(ep(Req({**self.payload,"display_name":"bad"}))[0],400)
        self.assertEqual(self.h.saved,[]);self.assertEqual(ep(Req({"display_name":"Synthetic"}))[0],200)
        self.assertEqual(len(calls),1)
    def test_public_account_default_not_exposed_to_admin_or_other_paths(self):
        f=function((root/"auth.py" if (root/"auth.py").is_file() else root/"tbt/services/auth.py"),"public_account",{"account_access":lambda *a,**kw:{"plan":"legend","status":"active"}})
        a=f(user,profile={"navigation_preferences":current_pref})
        b=f(user,profile={"navigation_preferences":current_pref},include_navigation=True)
        self.assertNotIn("navigation_preferences",a)
        self.assertEqual(b["navigation_preferences"],current_pref)
        self.assertEqual(a["plan"],b["plan"])
if __name__=="__main__":
    root=Path(sys.argv.pop(1) if len(sys.argv)>1 else "api")
    main()
