import unittest
from scripts.rehearse_recovery import Rehearsal


class Recovery(unittest.TestCase):
    def test_fault_then_fresh_snapshot(self):
        for reason, fields in [
            ("timeout", dict(error="timeout")), ("429", dict(error="429")),
            ("partial", dict(complete=False)), ("stale", dict(fresh=False)),
            ("import_failed", dict(error="import_failed")), ("missing_odds", dict(odds=0)),
            ("invalid", dict(fixtures=None)), ("technical", dict(error="unknown")),
        ]:
            with self.subTest(reason=reason):
                run = Rehearsal(live="old")
                for first in (True, False):
                    self.assertEqual(run.check("bad", published=True, **fields),
                                     (reason, first, "wait_for_next_snapshot"))
                    self.assertEqual(run.live, "old")
                self.assertEqual(run.check("new", published=True)[0], "verified")
                self.assertEqual(run.live, "new")

    def test_zero(self):
        run = Rehearsal()
        self.assertEqual(run.check("a", fixtures=0, odds=0, picks=0),
                         ("no_matches", True, "daily_summary"))
        self.assertEqual(run.check("a", picks=0), ("no_eligible", True, "daily_summary"))
        self.assertFalse(run.check("a", picks=0)[1])
        self.assertEqual(run.check("a", fixtures=0, complete=False)[0], "partial")

    def test_publish(self):
        run = Rehearsal(live="old")
        self.assertEqual(run.check("new"), ("publish_failed", True,
                         "verify_then_replay_same_artifact_once_if_absent"))
        self.assertEqual(run.check("new"), ("publish_failed", False, "verify_readback"))
        self.assertEqual(run.live, "old")
        self.assertEqual(run.check("new", published=True)[0], "verified")
        self.assertEqual(run.check("new")[2], "verify_readback")
