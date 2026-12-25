"""Regression coverage for bounded refresh identity scratch space."""
import gc
import unittest
import weakref
from collections import Counter
from dataclasses import replace
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from tbt.data import history_safety
from tbt.schemas import MatchRecord


def match(index):
    player1, player2 = f"p{index}", f"q{index}"
    return MatchRecord(
        match_id=f"match-{index}",
        tour="atp",
        scheduled_at=datetime(2025, 1, 1, tzinfo=timezone.utc) + timedelta(minutes=index),
        player1_id=player1,
        player1_name=player1,
        player2_id=player2,
        player2_name=player2,
        winner_id=player1,
        status="finished",
        surface="hard",
        tournament="Synthetic Open",
        provider_payload={"_tbt_provider_event_id": f"event-{index}"},
        stats={"p1_aces": 5.0},
    )


class HistoryRefreshMemoryTests(unittest.TestCase):
    def test_global_collisions_are_protected_outside_incoming_keys(self):
        clean, left, right = match(0), match(1), match(2)
        right = replace(right, provider_payload=left.provider_payload.copy())
        updated = replace(clean, stats={"p1_aces": 5.0, "p2_aces": 4.0})
        safe, accepted, report = history_safety.merge_trusted_history_batch(
            [clean, left, right], [updated]
        )
        self.assertEqual(len(safe), 3)
        self.assertEqual(accepted, [updated])
        self.assertEqual(report["protected_existing_rows"], 2)
        self.assertEqual(report["quarantined_rows"], 0)
        self.assertIn(left, safe)
        self.assertIn(right, safe)
        self.assertEqual(safe[0].stats["p2_aces"], 4.0)

    def test_frozen_identity_cannot_change(self):
        original = match(0)
        changed = replace(original, match_id="different-canonical-id")
        safe, accepted, report = history_safety.merge_trusted_history_batch(
            [original], [changed]
        )
        self.assertEqual(len(safe), 1)
        self.assertEqual(safe[0].match_id, original.match_id)
        self.assertEqual(accepted, [])
        self.assertEqual(report["original_identity_corrections_rejected"], 1)
        self.assertEqual(report["quarantined_rows"], 1)

    def test_only_one_large_string_identity_counter_alive_at_once(self):
        # Detect simultaneous full-corpus reference tables deterministically,
        # without machine-dependent RSS thresholds. Tuple-valued identity
        # comparison Counters are a different operation and excluded here.
        active = 0
        high_water = 0

        def released():
            nonlocal active
            active -= 1

        class TrackedCounter(Counter):
            def __init__(self, iterable=None, **kw):
                nonlocal active, high_water
                super().__init__(iterable, **kw)
                if len(self) > 500 and all(isinstance(key, str) for key in self):
                    gc.collect()
                    active += 1
                    high_water = max(high_water, active)
                    weakref.finalize(self, released)

        rows = [match(i) for i in range(1000)]
        # Exercises the recursive protected-collision path, making sure the
        # outer invocation does not retain its count tables while it recurses.
        rows[-1] = replace(rows[-1], provider_payload=rows[-2].provider_payload.copy())
        with patch.object(history_safety, "Counter", TrackedCounter):
            safe, accepted, report = history_safety.merge_trusted_history_batch(
                rows, [match(1000)]
            )
        self.assertEqual(len(safe), 1001)
        self.assertEqual(len(accepted), 1)
        self.assertEqual(report["protected_existing_rows"], 2)
        self.assertEqual(high_water, 1)


if __name__ == "__main__":
    unittest.main()
