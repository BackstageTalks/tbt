"""Offline diagnostic classifications on synthetic rendered details."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from test_fortuna_aces_quotes import CAPTURE, URL, html, option, report
from fortuna_aces_capture import parse_detail
from replay_fortuna_pairs import replay, replay_event


class ArchiveReplay(unittest.TestCase):
    def test_group_rejections_and_accepted_variants(self):
        over, under = option("over"), option("under")
        name = "Zápas: Počet es Ben Shelton"
        cases = [
            (name, [over, under], "complete", 1),
            (name, [dict(over, longName="Viac ako 10,5"), dict(under, longName="Menej ako 10,5")], "complete", 1),
            (name, [dict(over, longName="Over 10.5"), dict(under, longName="Under 10.5")], "complete", 1),
            (name, [over], "one_sided", 0),
            (name, [dict(over, odds=False)], "invalid_or_closed_outcome", 0),
            (name, [over, dict(under, longName="- 9.5")], "different_lines", 0),
            (name, [over, dict(under, marketId="ufo:mkt:other")], "one_sided", 0),
            ("Zápas: Počet es", [over, under], "player_unmatched_or_ambiguous", 0),
            ("Počet gemov", [over, under], "no_recognized_player_aces_market", 0),
        ]
        for label, rows, reason, count in cases:
            for players in (("Ben Shelton", "Alexander Zverev"), ("Alexander Zverev", "Ben Shelton")):
                with self.subTest(label=label, reason=reason, players=players):
                    source = html(players=players, markets=[(label, rows)])
                    self.assertEqual(replay_event(parse_detail(source, URL, CAPTURE)), (reason, count))

    def test_historical_counters_and_corrupt_evidence(self):
        data = report()
        event = data["events_in_target_window"][0]
        data["events_in_target_window"] = [
            event, dict(event, source_sha256="bad"), dict(event, captured_at=None),
            dict(event, captured_at=event["scheduled_at"]),
        ]
        with TemporaryDirectory() as directory:
            path = Path(directory) / "fixture.json"
            path.write_text(json.dumps(data))
            result = replay(path)
        self.assertIsNone(result["detail_stop_skipped"])
        self.assertEqual(result["replayed_pairs"], 1)
        self.assertEqual(result["replayed_details_by_reason"], {
            "complete": 1, "unreplayable_evidence": 1,
            "missing_capture_time": 1, "already_started": 1,
        })
