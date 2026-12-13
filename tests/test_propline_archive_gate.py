from datetime import datetime, timezone
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from wait_propline_archive import wait_for_archive


class Gate(unittest.TestCase):
    def test_wait_then_verified_no_market_in_winter_and_summer(self):
        for month, hour in ((12, 22), (7, 21)):
            start = datetime(2026, month, 12, hour, 1, tzinfo=timezone.utc)
            now = start.replace(hour=23, minute=12)
            day = f"2026-{month:02d}-13"
            report = dict(schema=1, source="propline_free", target_betting_day=day,
                          captured_at=start.isoformat(), provider_requests=1,
                          provider_event_requests=0, provider_paid_calls=0,
                          status="no_exact_aces_market_available", cdb_writes=0,
                          published_picks_changed=0, coverage_truncated=False,
                          events_in_target_window=[])
            read = Mock(side_effect=[(None, "cdb_unavailable"), (report, "cdb_verified")])
            sleep = Mock()
            wait_for_archive(clock=lambda: now, read=read, sleep=sleep)
            read.assert_called_with(day=day, now=now)
            sleep.assert_called_once_with(60)
            with self.assertRaises(RuntimeError):
                wait_for_archive(clock=lambda: now, attempts=1,
                                 read=lambda **kw: (dict(report, captured_at=start.replace(hour=15).isoformat()), "cdb_verified"))
            with self.assertRaises(ValueError):
                wait_for_archive(clock=lambda: now, attempts=1,
                                 read=lambda **kw: (dict(report, coverage_truncated=True), "cdb_verified"))

    def test_absence_corruption_and_cutoff_block(self):
        now = datetime(2026, 12, 12, 22, 10, tzinfo=timezone.utc)
        for status in ("cdb_checksum_mismatch", "cdb_unavailable"):
            with self.assertRaises(RuntimeError):
                wait_for_archive(clock=lambda: now, attempts=1, read=lambda **kw: (None, status))
        read = Mock()
        with self.assertRaises(RuntimeError):
            wait_for_archive(clock=lambda: now.replace(hour=23, minute=55), read=read)
        read.assert_not_called()

    def test_no_bypass_or_deadlock(self):
        source = (Path(__file__).resolve().parents[1] / ".github/workflows/propline-nightly-closeout.yml").read_text()
        archive, collect = source.split("  collect:\n")
        self.assertIn("run: python scripts/wait_propline_archive.py", archive)
        self.assertNotIn("concurrency:", archive)
        self.assertNotIn("if:", archive)
        self.assertIn("needs: archive", collect)
        self.assertIn("group: propline-nightly-closeout", collect)
