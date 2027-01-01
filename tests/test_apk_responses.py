import json
import unittest
from scripts.apk_responses import aggregate, SIZES

DAY = "2026-12-30"
PATH = next(iter(SIZES))


def line(**changes):
    row = dict(day=DAY, path=PATH, method="GET", status=200,
               completed=True, body_bytes=3988045)
    return json.dumps({**row, **changes})


class Responses(unittest.TestCase):
    def test_full_only(self):
        rows = [line(), line(method="HEAD"), line(status=206), line(status=304),
                line(completed=False), line(body_bytes=10), line(status=500), line()]
        self.assertEqual(aggregate(DAY, rows), {"utc_day": DAY, "full_responses": {PATH: 2}})

    def test_fail_closed(self):
        for rows in ([], [line(ip="private")], [line(path=PATH+"?test")],
                     [line(day="2026-12-29")], [line(), "broken"]):
            with self.assertRaises(ValueError):
                aggregate(DAY, rows)
