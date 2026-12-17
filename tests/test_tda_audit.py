"""No network or release credentials are needed."""
import unittest
from types import SimpleNamespace
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from tda_audit import cells, link, offline


class TdaAuditTests(unittest.TestCase):
    def test_parser(self):
        offline()
        self.assertEqual(list(cells({"break_points_won": {"loser": {"won": 0}},
                                     "aces": {"winner": -1, "loser": True}}, (2, 1))),
                         [("p1_return_break_points_converted_count", 0)])

    def test_unique_and_aligned(self):
        row = dict(tour="women", winner={"name": "Test A."}, loser={"name": "Other B."})
        m = SimpleNamespace(tour="wta", player1_id="x", player2_id="y", winner_id="y",
                            player1_name="Bea Other", player2_name="Anne Test")
        self.assertEqual(link(row, [m]), (1, m, (2, 1)))
        self.assertIsNone(link(row, [m, m]))
        m.winner_id = "x"
        self.assertIsNone(link(row, [m]))
        m.winner_id = "y"
        m.tour = "atp"
        self.assertIsNone(link(row, [m]))

    def test_daily_gate(self):
        from datetime import datetime
        from tda_audit import dispatch_gate
        for stamp in ("2026-03-29T05:15:00Z", "2026-10-25T06:15:00Z"):
            row = dict(id=2, run_number=2, created_at=stamp)
            history = dict(total_count=1, workflow_runs=[row])
            now = datetime.fromisoformat(stamp)
            self.assertTrue(dispatch_gate(history, "2", now))
            history["workflow_runs"].append(dict(row,id=1,run_number=1,conclusion="cancelled"))
            history["total_count"] = 2
            self.assertFalse(dispatch_gate(history, "2", now))
            history["total_count"] = 3
            with self.assertRaises(ValueError):
                dispatch_gate(history, "2", now)

    def test_preflight_and_transport_failure(self):
        import json, os, pickle, tempfile
        from datetime import datetime, timedelta
        from unittest.mock import patch
        import tda_audit as audit
        from pathlib import Path
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {
            **{k:k for k in audit.PROJECTS}, "RUNNER_TEMP":tmp,
            "TDA_APPROVED_CAPS":json.dumps(dict.fromkeys(audit.PROJECTS,1))}, clear=True):
            day = datetime.now(audit.LOCAL).date()-timedelta(days=1)
            path = Path(tmp,"tda.snapshot")
            with patch.object(audit.httpx,"get") as transport:
                audit.preflight()
                for contents in (b"broken", pickle.dumps((day.isoformat(),[]))):
                    path.write_bytes(contents)
                    with self.assertRaises((ValueError,pickle.UnpicklingError)):
                        audit.run()
                transport.assert_not_called()
                row = SimpleNamespace(is_completed=True,scheduled_at=datetime.combine(day,datetime.min.time()))
                for failure in (audit.httpx.ReadTimeout("fixture"), KeyboardInterrupt(),
                                audit.httpx.HTTPStatusError("429",request=None,response=None)):
                    path.write_bytes(pickle.dumps((day.isoformat(),[row])))
                    transport.side_effect = failure
                    with self.assertRaises((RuntimeError,KeyboardInterrupt)):
                        audit.run()
                    transport.assert_called_once()
                    transport.reset_mock()

    def test_readonly_quality_report(self):
        import contextlib, io, json, os, pickle, tempfile
        from datetime import datetime, timedelta
        from unittest.mock import Mock, patch
        import tda_audit as audit
        day = datetime.now(audit.LOCAL).date()-timedelta(days=1)
        match = SimpleNamespace(tour="atp",match_id="fixture",player1_id="a",player2_id="b",
            winner_id="a",player1_name="Eva Test",player2_name="Bee Other",stats={},
            is_completed=True,scheduled_at=datetime.combine(day,datetime.min.time()))
        result = dict(id="mt_a",date=day.isoformat(),tour="men",tournament={"tier":"challenger"},
                      winner={"name":"Eva Test","id":"pl_a"},loser={"name":"Bee Other","id":"pl_b"})
        def fake(url, **kwargs):
            resp = Mock()
            data = [result] if url.endswith("yesterday?tour=men&tier=challenger") else []
            if url.endswith("/matches/mt_a"):
                data = dict(result,stats={"match":{"aces":{"winner":0}}})
            elif url.endswith(("/moves","/odds")):
                data = {}
            resp.status_code=200
            resp.json.return_value={"data":data}
            return resp
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, {
            **{k:k for k in audit.PROJECTS}, "RUNNER_TEMP":tmp,
            "TDA_APPROVED_CAPS":json.dumps(dict.fromkeys(audit.PROJECTS,3))}, clear=True):
            Path(tmp,"tda.snapshot").write_bytes(pickle.dumps((day.isoformat(),[match])))
            buf=io.StringIO()
            with patch.object(audit.httpx,"get",side_effect=fake), patch.object(audit.time,"sleep"), contextlib.redirect_stdout(buf):
                audit.run()
            self.assertEqual(len(buf.getvalue().splitlines()),7)
            self.assertIn('"candidate_aces": 1',buf.getvalue())
