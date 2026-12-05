from datetime import datetime, timezone
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from hourly_extras_queue import HourlyExtrasQueue


def match(tour, day):
    return SimpleNamespace(tour=tour, scheduled_at=datetime(2023, 5, day, tzinfo=timezone.utc))


class HourlyExtrasQueueTests(unittest.TestCase):
    def test_two_weak_samples_stop_without_revisiting_first_cohort(self):
        rows = [match("atp", 1), match("atp", 2), match("wta", 1), match("atp", 15)]
        queue = HourlyExtrasQueue(rows, 0.5)
        seen = []
        for row in queue:
            seen.append(row)
            queue.observe(len(seen) * 101, len(seen) * 33)
        self.assertEqual(seen, [rows[0], rows[2]])
        self.assertTrue(queue.stopped)

    def test_recovery_measured_independently_and_keeps_candidate_order(self):
        rows = [match("atp", 1), match("atp", 2), match("atp", 8), match("wta", 8)]
        queue = HourlyExtrasQueue(rows, 0.5)
        seen = []
        for row, (calls, gains) in zip(queue, [(101, 10), (201, 60), (202, 61)]):
            seen.append(row)
            queue.observe(calls, gains)
        self.assertEqual(seen, [rows[0], rows[2], rows[3]])
        self.assertFalse(queue.stopped)

    def test_no_alternative_and_no_retry_of_sampled_week(self):
        rows = [match("atp", 1), match("atp", 2)]
        queue = HourlyExtrasQueue(rows, 0.5)
        it = iter(queue)
        self.assertIs(next(it), rows[0])
        queue.observe(100, 0)
        self.assertEqual(list(it), [])

    def test_circuit_only_uses_paid_attempts(self):
        rows = [match("atp", 1), match("atp", 2), match("atp", 3)]
        queue = HourlyExtrasQueue(rows, 0.5)
        for row in queue:
            queue.observe(99, 0)
        self.assertFalse(queue.blocked)
