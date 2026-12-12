import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from odds_snapshot import MAX_CALLS, allowed, collect, slot_start


class SnapshotTest(unittest.TestCase):
    def test_budget_window_prices_and_duplicates(self):
        now = datetime(2026, 12, 12, 10, tzinfo=timezone.utc)
        event = dict(id='1', home_team='A', away_team='B', commence_time=(now + timedelta(hours=4)).isoformat(),
                     bookmakers=[dict(key='book', markets=[dict(key='h2h', outcomes=[
                         dict(name='A', price=-150), dict(name='A', price=-150)])])])
        board = [dict(event, id=str(i)) for i in range(80)]
        urls = []

        def fetch(url):
            urls.append(url)
            if '/events/' in url:
                return dict(event, id=url.split('/events/')[1].split('/')[0]), 900
            return board + [dict(event, id='999', commence_time=(now + timedelta(hours=49)).isoformat())], 900

        report = collect(slot_start(now), fetch, lambda: now)
        self.assertEqual(len(urls), MAX_CALLS)
        self.assertEqual(len(report['rows']), 80)
        self.assertEqual(report['rows'][0]['odds'], 1.666667)

    def test_morning_protection_cet_and_cest(self):
        for month, hour in [(12, 4), (7, 3)]:
            now = datetime(2026, month, 12, hour, 30, tzinfo=timezone.utc)
            self.assertFalse(allowed(now))
            self.assertFalse(allowed(now + timedelta(minutes=45)))
            self.assertTrue(allowed(now + timedelta(minutes=46)))


if __name__ == '__main__':
    unittest.main()
