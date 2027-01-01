"""Offline route and transport integration using only synthetic account stores."""
import io
import json
import unittest
from unittest.mock import patch
from tbt.providers import allsports_research_quota as q
from tbt.providers import allsports_quota_client as c
from tbt.services import allsports_quota_route as route

PEPPER = b"p" * 32
PROOF = q.fingerprint("fake-key", PEPPER)
TOK = {"TTBT2": "A"*32, "HBT2": "B"*32, "tbt": "C"*32}

def env():
    result = {var: TOK[repo] for repo, var in route.TOKENS.items()}
    result.update(ALLSPORTS_SHARED_QUOTA_ENABLED="true",
                  ALLSPORTS_SHARED_QUOTA_MIGRATION_READY="true")
    result["ALLSPORTS_SHARED_QUOTA_REGISTRY"] = json.dumps([
        dict(repo=repo, alias="RA", account="a", fingerprint=PROOF)
        for repo in TOK])
    return result

class Store:
    def __init__(self):
        self.row = dict(schema=1, status="observed", limit=100,
                        remaining=7, reset_at=6000)
        self.n = 0

    def read(self, slot):
        assert slot == "a"
        return self.n, self.row

    def cas(self, slot, version, candidate):
        assert slot == "a"
        if version != self.n:
            return False
        self.row = candidate
        self.n += 1
        return True

class Reply(io.BytesIO):
    def __init__(self, status, raw, headers=None):
        super().__init__(raw)
        self.status = status
        self.headers = headers or {}

class Wire:
    def __init__(self):
        self.store = Store()
        self.env = env()
        self.calls = []
        self.remaining = 7
        self.fail = None
        self.receipt_timeout = False

    def open(self, request, timeout):
        self.calls.append(request.full_url)
        if request.full_url.startswith(c.CONTROL):
            action = request.full_url.removeprefix(c.CONTROL)
            if action == "finish" and self.receipt_timeout:
                raise TimeoutError
            code, payload = route.handle(action, json.loads(request.data),
                request.get_header("Authorization"), self.env, lambda: self.store, lambda: 1000)
            return Reply(code, json.dumps(payload).encode())
        assert request.full_url.startswith("https://" + c.HOST + "/api/")
        assert request.get_header("X-rapidapi-key") == "fake-key"
        self.remaining -= 1
        if self.fail == "timeout":
            raise TimeoutError
        status = 429 if self.fail == "429" else 200
        hdr = dict(zip(c.QUOTA_HEADERS, ("100", str(self.remaining), "4999")))
        return Reply(status, b"{}", hdr if self.fail != "header" else {})

class Integration(unittest.TestCase):
    def test_exact_cross_repo_wire_and_provider_floor(self):
        wire = Wire()
        tt = c.AccountClient("TTBT2", "RA", "fake-key", PEPPER, TOK["TTBT2"], enabled=True, opener=wire)
        hb = c.AccountClient("HBT2", "RA", "fake-key", PEPPER, TOK["HBT2"], enabled=True, opener=wire)
        self.assertEqual(tt.get("/api/table-tennis/category/1369/events/1/1/2025"), (200,b"{}"))
        self.assertEqual(hb.get("/api/handball/matches/1/1/2025"), (200,b"{}"))
        with self.assertRaises(c.Stop):
            tt.get("/api/table-tennis/category/1369/events/2/1/2025")
        self.assertEqual(wire.calls[::3][:2], [c.CONTROL+"reserve"]*2)
        self.assertEqual(wire.remaining, 5)
        self.assertEqual(wire.store.row["remaining"], 5)

    def test_disabled_no_wire(self):
        wire = Wire()
        tt = c.AccountClient("TTBT2", "RA", "fake-key", PEPPER, TOK["TTBT2"], opener=wire)
        with self.assertRaises(c.Stop):
            tt.get("/api/table-tennis/test")
        self.assertEqual(wire.calls, [])
        wire.env.pop("ALLSPORTS_SHARED_QUOTA_MIGRATION_READY")
        tt = c.AccountClient("TTBT2", "RA", "fake-key", PEPPER, TOK["TTBT2"], enabled=True, opener=wire)
        with self.assertRaises(c.Stop):
            tt.get("/api/table-tennis/test")
        self.assertEqual(wire.calls, [c.CONTROL+"reserve"])
        self.assertEqual(wire.store.n, 0)

    def test_token_scopes_and_no_shared_fallback(self):
        wire = Wire()
        wire.env[route.TOKENS["HBT2"]] = TOK["TTBT2"]
        tt = c.AccountClient("TTBT2", "RA", "fake-key", PEPPER, TOK["TTBT2"], enabled=True, opener=wire)
        with self.assertRaises(c.Stop):
            tt.get("/api/table-tennis/test")
        self.assertEqual(wire.store.n, 0)
        self.assertEqual(len(wire.calls), 1)
        with self.assertRaises(c.Stop):
            tt.get("/api/table-tennis/test")
        self.assertEqual(len(wire.calls), 1)

    def test_provider_errors_freeze_account(self):
        for fail in ("timeout", "429", "header"):
            wire = Wire()
            wire.fail = fail
            tt = c.AccountClient("TTBT2", "RA", "fake-key", PEPPER, TOK["TTBT2"], enabled=True, opener=wire)
            with self.assertRaises(c.Stop):
                tt.get("/api/table-tennis/test")
            self.assertEqual(wire.store.row["status"], "held")
            self.assertEqual(len(wire.calls), 3)
            hb = c.AccountClient("HBT2", "RA", "fake-key", PEPPER, TOK["HBT2"], enabled=True, opener=wire)
            with self.assertRaises(c.Stop):
                hb.get("/api/handball/test")
            self.assertEqual(len(wire.calls), 4)

    def test_lost_receipt_pending_blocks_other_sport(self):
        wire = Wire()
        wire.receipt_timeout = True
        tt = c.AccountClient("TTBT2", "RA", "fake-key", PEPPER, TOK["TTBT2"], enabled=True, opener=wire)
        with self.assertRaises(c.Stop):
            tt.get("/api/table-tennis/test")
        self.assertEqual(wire.store.row["status"], "pending")
        hb = c.AccountClient("HBT2", "RA", "fake-key", PEPPER, TOK["HBT2"], enabled=True, opener=wire)
        with self.assertRaises(c.Stop):
            hb.get("/api/handball/test")
        self.assertEqual(wire.remaining, 6)

    def test_migration_requires_all_current_evidence(self):
        registry = route.registry_from_config(env())
        proof = {"a": dict(limit=100, remaining=40, reset_at=6000, observed_at=999)}
        opts = dict(now=1000, legacy_stop_verified=True, gateway_monthly_verified=True, bandwidth_verified=True)
        self.assertEqual(route.migration_candidates(registry, proof, **opts)["a"]["remaining"], 40)
        for missing in ("legacy_stop_verified", "gateway_monthly_verified", "bandwidth_verified"):
            with self.assertRaises(q.Denied):
                route.migration_candidates(registry, proof, **{**opts, missing:False})
        with self.assertRaises(q.Denied):
            route.migration_candidates(registry, {}, **opts)
        with self.assertRaises(q.Denied):
            route.migration_candidates(registry, {"a":{**proof["a"], "observed_at":1}}, **opts)

    def test_real_route_denies_bad_token_before_body_or_storage(self):
        import function_app as api
        class Request:
            headers = {}
            route_params = {"action":"reserve"}
            def get_body(self):
                raise AssertionError("unauthorized body access")
        request = Request()
        config = env()
        with patch.dict(route.os.environ, config, clear=True):
            with patch.object(route, "azure_store", side_effect=AssertionError("storage touched")):
                for headers in ({}, {"Authorization":"Bearer wrong"},
                                {"Authorization":"Bearer " + TOK["TTBT2"][:20]}):
                    request.headers = headers
                    response = api.internal_allsports_quota(request)
                    self.assertEqual(response.status_code, 403)
                    self.assertEqual(response.headers["Cache-Control"], "no-store")
                    direct = route.http_handler(request, "reserve", api.response)
                    self.assertEqual(direct.status_code, 403)
                request.headers = {"Authorization":"Bearer " + TOK["TTBT2"]}
                self.assertTrue(api._allsports_worker_token_ok(request))
                config[route.TOKENS["HBT2"]] = TOK["TTBT2"]
                with patch.dict(route.os.environ, config, clear=True):
                    self.assertFalse(api._allsports_worker_token_ok(request))
                    self.assertEqual(api.internal_allsports_quota(request).status_code,403)

    def test_invalid_repo_path_never_reserves(self):
        wire = Wire()
        tt = c.AccountClient("TTBT2", "RA", "fake-key", PEPPER, TOK["TTBT2"], enabled=True, opener=wire)
        with self.assertRaises(c.Stop):
            tt.get("/api/handball/test")
        self.assertEqual(wire.calls, [])

if __name__ == "__main__":
    unittest.main()
