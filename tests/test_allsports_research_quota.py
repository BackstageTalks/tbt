"""Offline exact shared account / ETag / receipt tests."""
import json
import unittest
from tbt.providers import allsports_research_quota as q

PEPPER = b"x" * 32
A = q.fingerprint("syntheticA", PEPPER)
B = q.fingerprint("syntheticB", PEPPER)
REG = {("TTBT2", "RA1"): ("subscription-1", A),
       ("HBT2", "DIFFERENT_ALIAS"): ("subscription-1", B),
       ("tbt", "RA1"): ("subscription-1", A)}

def record(remaining=7, reset=6000):
    return {"schema": 1, "status": "observed", "remaining": remaining,
            "limit": 100, "reset_at": reset}

def hdr(remaining=6, reset=4999):
    return {"x-ratelimit-requests-limit": "100",
            "x-ratelimit-requests-remaining": str(remaining),
            "x-ratelimit-requests-reset": str(reset)}

class Entity(dict):
    def __init__(self, value, etag):
        super().__init__(payload=json.dumps(value))
        self.metadata = {"etag": str(etag)}

class Clash(Exception):
    status_code = 412

class FakeAzure:
    def __init__(self, value):
        self.value = value
        self.etag = 1
        self.race = None
        self.uncertain = False
        self.write_count = 0

    def get_entity(self, **kw):
        assert kw == {"partition_key": q.PARTITION, "row_key": "subscription-1"}
        return Entity(self.value, self.etag)

    def update_entity(self, entity, **kw):
        assert kw["mode"] == "replace" and kw["match_condition"] == "IfNotModified"
        assert entity["PartitionKey"] == q.PARTITION and entity["RowKey"] == "subscription-1"
        if self.race:
            self.value = self.race
            self.race = None
            self.etag += 1
        if kw["etag"] != str(self.etag):
            raise Clash()
        self.value = json.loads(entity["payload"])
        self.etag += 1
        self.write_count += 1
        if self.uncertain:
            raise TimeoutError("synthetic")

class TestQuota(unittest.TestCase):
    def setUp(self):
        self.table = FakeAzure(record())
        self.store = q.AzureAccountStore(self.table, "IfNotModified")
        self.now = 1000
        self.seq = 0
        def seq():
            self.seq += 1
            return f"{self.seq:032x}"
        self.tt = q.ResearchQuota(REG, self.store, enabled=True,
                                  clock=lambda: self.now, nonce_factory=seq)
        self.hb = q.ResearchQuota(REG, self.store, enabled=True,
                                  clock=lambda: self.now, nonce_factory=seq)

    def test_default_off_and_unapproved_bindings(self):
        with self.assertRaisesRegex(q.Denied, "disabled"):
            q.ResearchQuota(REG, self.store).reserve("TTBT2", "RA1", A)
        with self.assertRaisesRegex(q.Denied, "unapproved_binding"):
            self.tt.reserve("TTBT2", "RA1", B)
        self.assertEqual(self.table.write_count, 0)
        broken = dict(REG)
        broken["HBT2", "RA2"] = ("subscription-2", A)
        with self.assertRaisesRegex(q.Denied, "duplicate_credential_budget"):
            q.account(broken, "TTBT2", "RA1", A)

    def test_cross_sport_same_provider_window(self):
        n = self.tt.reserve("TTBT2", "RA1", A)
        with self.assertRaisesRegex(q.Denied, "unverified_or_pending"):
            self.hb.reserve("HBT2", "DIFFERENT_ALIAS", B)
        with self.assertRaisesRegex(q.Denied, "receipt_mismatch"):
            self.hb.finish("HBT2", "DIFFERENT_ALIAS", B, n, 200, hdr())
        self.tt.finish("TTBT2", "RA1", A, n, 200, hdr())
        n2 = self.hb.reserve("HBT2", "DIFFERENT_ALIAS", B)
        self.hb.finish("HBT2", "DIFFERENT_ALIAS", B, n2, 200, hdr(5))
        with self.assertRaisesRegex(q.Denied, "provider_reserve"):
            self.tt.reserve("tbt", "RA1", A)
        self.assertEqual(self.table.write_count, 4)

    def test_race_refuses_second_reservation(self):
        self.table.race = q.plan_reserve(record(), 1000, "f"*32, "HBT2")
        with self.assertRaisesRegex(q.Denied, "unverified_or_pending"):
            self.tt.reserve("TTBT2", "RA1", A)
        self.assertEqual(self.table.write_count, 0)

    def test_timeout_unknown_spend_no_retry_even_after_reset(self):
        self.table.uncertain = True
        with self.assertRaisesRegex(q.Denied, "storage_write_uncertain"):
            self.tt.reserve("TTBT2", "RA1", A)
        self.assertEqual(self.table.write_count, 1)
        self.now = 90000
        with self.assertRaisesRegex(q.Denied, "unverified_or_pending"):
            self.hb.reserve("HBT2", "DIFFERENT_ALIAS", B)
        self.assertEqual(self.table.write_count, 1)

    def test_provider_rollover_requires_response_evidence(self):
        self.table.value = record(5, 6000)
        self.now = 5900
        with self.assertRaisesRegex(q.Denied, "reset_guard"):
            self.tt.reserve("TTBT2", "RA1", A)
        self.now = 6000
        n = self.tt.reserve("TTBT2", "RA1", A)
        self.tt.finish("TTBT2", "RA1", A, n, 200, hdr(99, 86000))
        self.assertEqual(self.table.value["remaining"], 99)
        with self.assertRaisesRegex(q.Denied, "receipt_mismatch"):
            self.tt.finish("TTBT2", "RA1", A, n, 200, hdr(99, 86000))

    def test_unknown_bootstrap_and_bad_headers_hold(self):
        self.table.value = None
        with self.assertRaisesRegex(q.Denied, "unverified_or_pending"):
            self.tt.reserve("TTBT2", "RA1", A)
        self.table.value = record()
        n = self.tt.reserve("TTBT2", "RA1", A)
        self.tt.finish("TTBT2", "RA1", A, n, 200, {})
        self.assertEqual(self.table.value["status"], "held")
        with self.assertRaisesRegex(q.Denied, "unverified_or_pending"):
            self.hb.reserve("HBT2", "DIFFERENT_ALIAS", B)

    def test_refused_provider_status_does_not_restore_balance(self):
        for status in (401, 403, 429, 500, None):
            self.table.value = record()
            n = self.tt.reserve("TTBT2", "RA1", A)
            self.tt.finish("TTBT2", "RA1", A, n, status, hdr())
            self.assertEqual(self.table.value["status"], "held")
            with self.assertRaisesRegex(q.Denied, "unverified_or_pending"):
                self.hb.reserve("HBT2", "DIFFERENT_ALIAS", B)

    def test_non_decreasing_header_holds(self):
        n = self.tt.reserve("TTBT2", "RA1", A)
        self.tt.finish("TTBT2", "RA1", A, n, 200, hdr(7))
        self.assertEqual(self.table.value["reason"], "contradictory_window")

    def test_rollover_header_unproved_holds(self):
        self.table.value = record(5, 6000)
        self.now = 6000
        n = self.tt.reserve("TTBT2", "RA1", A)
        self.tt.finish("TTBT2", "RA1", A, n, 200, hdr(99, 1))
        self.assertEqual(self.table.value["reason"], "reset_unproven")

if __name__ == "__main__":
    unittest.main()
