"""No network or release credentials are needed."""
import unittest
from types import SimpleNamespace
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[1] / "scripts")]
from tda_audit import cells, link, offline


class TdaAuditTests(unittest.TestCase):
    def setUp(self):
        from unittest.mock import patch
        self.net = patch("socket.socket.connect",side_effect=AssertionError).start()
        self.addCleanup(patch.stopall)
        self.addCleanup(self.net.assert_not_called)
        # The full suite can import the writer before these tests run.
        # Trap actual writes regardless of collection order.
        writer = sys.modules.get("offline_exact_cdb_write")
        if writer is None:
            writer = SimpleNamespace(write_exact_stats_partition=None)
            sys.modules["offline_exact_cdb_write"] = writer
            self.addCleanup(sys.modules.pop, "offline_exact_cdb_write")
        guard = patch.object(writer,"write_exact_stats_partition",side_effect=AssertionError)
        blocked = guard.start()
        self.addCleanup(guard.stop)
        self.addCleanup(blocked.assert_not_called)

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

    def setup_day(self, hour="07:15"):
        from datetime import datetime, timedelta
        import tda_audit as audit
        from test_tennis_jobs import fake_state
        day = datetime.now(audit.LOCAL).date() - timedelta(days=1)
        h, m = map(int, hour.split(":"))
        now = datetime.now(audit.LOCAL).replace(hour=h, minute=m)
        match = SimpleNamespace(tour="atp", match_id="fixture", player1_id="a", player2_id="b",
            winner_id="a", player1_name="Eva Test", player2_name="Bee Other", stats={}, surface="hard",
            is_completed=True, scheduled_at=datetime.combine(day, datetime.min.time()))
        state, files = fake_state("tda")
        return audit, day.isoformat(), [match], (lambda: now), state, files

    def test_accounts_switch(self):
        import os
        from unittest.mock import patch
        import tda_audit as audit
        with patch.dict(os.environ, {k: k for k in audit.PROJECTS}):
            self.assertEqual(audit.selected("main"), ["TDA"])
            self.assertEqual(len(audit.selected("main,B,BT,D,K,L,M")), 7)
            for bad in ("X", "main,,Z"):
                with self.assertRaises(SystemExit):
                    audit.selected(bad)
            os.environ["TDA_B"] = "TDA"
            with self.assertRaises(SystemExit):
                audit.selected("main,B")

    def test_failed_snapshot_leaves_day_open_and_timeout_closes_it(self):
        from unittest.mock import patch
        audit, day, rows, clock, state, files = self.setup_day()
        with patch.dict("os.environ", {"TDA": "k"}), patch.object(audit.httpx, "get") as get, \
                patch.object(audit.time, "sleep"):
            def broken():
                raise RuntimeError("CDB checksum mismatch")
            with self.assertRaises(RuntimeError):
                audit.execute(state, ["TDA"], broken, clock)
            get.assert_not_called()
            self.assertEqual(state.data, {})
            get.side_effect = audit.httpx.ReadTimeout("x")
            with self.assertRaises(RuntimeError):
                audit.execute(state, ["TDA"], lambda: (day, rows), clock)
            get.assert_called_once()
            from test_tennis_jobs import fake_state
            again, _ = fake_state("tda", files)  # new runner, same storage
            audit.execute(again, ["TDA"], lambda: (day, rows), clock)
            get.assert_called_once()

    def test_snapshot_waits_out_a_cdb_publication_but_not_corruption(self):
        from unittest.mock import patch
        audit, _, rows, _, _, _ = self.setup_day()
        race = RuntimeError("Canonical release bundle checksum mismatch history-2026.parquet")
        with patch.object(audit.time, "sleep") as sleep, patch.object(audit.httpx, "get") as get:
            with patch.object(audit, "fetch_year", side_effect=[race, race, (rows, "sha")]):
                self.assertEqual(audit.snapshot()[1], rows)
            self.assertEqual(sleep.call_count, 2)
            with patch.object(audit, "fetch_year", side_effect=race) as fetch:
                with self.assertRaises(RuntimeError):
                    audit.snapshot()
            self.assertEqual(fetch.call_count, 5)
            get.assert_not_called()

    def test_empty_day_is_reported_without_calls(self):
        from unittest.mock import patch
        from tennis_state import missed
        audit, day, _, clock, state, _ = self.setup_day()
        with patch.object(audit.httpx, "get") as get:
            audit.execute(state, ["TDA"], lambda: (day, []), clock)
            get.assert_not_called()
        today = clock().date().isoformat()
        self.assertFalse(missed(state, today))

    def test_readonly_quality_report(self):
        import contextlib, io
        from unittest.mock import Mock, patch
        audit, day, rows, clock, state, _ = self.setup_day()
        rows[0].stats.update(total_sets=2, p1_sets_won=2, p2_sets_won=0,
                             p1_set1_games=6, p2_set1_games=3, p1_set2_games=6, p2_set2_games=2)
        result = dict(score="6-3 6-2", id="mt_a", date=day, tour="men", tournament={"tier": "challenger"},
                      winner={"name": "Eva Test", "id": "pl_a"}, loser={"name": "Bee Other", "id": "pl_b"})
        def fake(url, **kwargs):
            resp = Mock(status_code=200)
            data = [result] if url.endswith("yesterday?tour=men&tier=challenger") else []
            if url.endswith("/matches/mt_a"):
                data = dict(result, stats={"match": {"aces": {"winner": 0}}})
            elif url.endswith(("/moves", "/odds")):
                data = {}
            resp.json.return_value = {"data": data}
            return resp
        buf = io.StringIO()
        with patch.dict("os.environ", {k: k for k in audit.PROJECTS}), patch.object(audit.httpx, "get", side_effect=fake) as get, \
                patch.object(audit.time, "sleep"), contextlib.redirect_stdout(buf):
            audit.execute(state, list(audit.PROJECTS), lambda: (day, rows), clock)
        self.assertLessEqual(get.call_count, 35)
        self.assertEqual(len(buf.getvalue().splitlines()), 7)
        self.assertIn('"candidate_aces": 1', buf.getvalue())
        self.assertEqual(sum(state.data["days"][clock().date().isoformat()]["used"].values()), get.call_count)


if __name__ == "__main__":
    unittest.main()

def test_score_gate_and_dispatch():
    from tda_audit import verified_result
    m = SimpleNamespace(player1_id="a", player2_id="b", stats=dict(
        total_sets=2, p2_sets_won=2, p1_sets_won=0,
        p2_set1_games=6, p1_set1_games=3, p2_set2_games=6, p1_set2_games=2))
    r = dict(winner=dict(id="w"), loser=dict(id="l"), score="6-3 6-2")
    assert verified_result(r, {}, m, (2,1))
    assert not verified_result(r, {}, m, (1,2))
    assert not verified_result(r, dict(score="6-2 6-3"), m, (2,1))
    assert not verified_result(dict(r,score=None), {}, m, (2,1))
    workflow = (Path(__file__).parents[1]/".github/workflows/tda-cdb-audit.yml").read_text()
    assert "default: false" in workflow.split("check_only:",1)[1].split("permissions:",1)[0]
    assert 'CHECK_ONLY: ${{ inputs.check_only }}' in workflow
    assert 'if [[ "$CHECK_ONLY" == true ]]; then args+=(--check); fi' in workflow
