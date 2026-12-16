"""Offline analysis only. Pass private v1 hourly .json.gz paths to replay.

The old collector (bbbf6e6b) stamped one board then serial detail responses.
Only complete, unambiguous captures can be split this way. Output is counts
only. This cannot establish parity for unrequested markets or source clocks.
"""
import gzip
import json
import sys
import unittest
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path


def fixture(row):
    return tuple(row[k] for k in ("event_id", "home", "away", "scheduled_at"))


def split(report):
    calls = report["propline"]
    if report["schema"] != 1 or calls["error"] or calls["requests"] < 2:
        return None
    by_time = defaultdict(list)
    for row in report["rows"]:
        if row["provider"] == "propline":
            t = datetime.fromisoformat(row["captured_at"])
            if t.tzinfo is None or t >= datetime.fromisoformat(row["scheduled_at"]):
                return None
            by_time[t].append(row)
    if len(by_time) != calls["requests"]:
        return None
    first, *later = sorted(by_time)
    board = defaultdict(list)
    for row in by_time[first]:
        board[fixture(row)].append(row)
    pairs = []
    seen = set()
    for stamp in later:
        detail = by_time[stamp]
        key = fixture(detail[0])
        if key in seen or key not in board or any(fixture(r) != key for r in detail):
            return None
        seen.add(key)
        pairs.append((board[key], detail, (stamp - first).total_seconds()))
    return pairs


def summarize(reports):
    counts = Counter()
    books, events = defaultdict(set), set()
    stats = defaultdict(Counter)
    max_lag = 0
    for report in reports:
        pairs = split(report)
        if pairs is None:
            counts["excluded"] += 1
            continue
        counts["boards"] += 1
        counts["details"] += len(pairs)
        for board, detail, lag in pairs:
            events.add(detail[0]["event_id"])
            max_lag = max(max_lag, lag)
            for market in {r["market"] for r in board + detail}:
                # Preserve subject, exact line, selection and every quoted price.
                def prices(rows):
                    return Counter((r["bookmaker"], r["subject"], r["line"], r["selection"], r["odds"])
                                   for r in rows if r["market"] == market)

                bulk, single = prices(board), prices(detail)
                books[market].update(k[0] for k in single)
                bk = {k[:-1] for k in bulk}
                sk = {k[:-1] for k in single}
                stats[market].update(
                    bulk=bulk.total(), detail=single.total(), equal=(bulk & single).total(),
                    detail_only=len(sk - bk), bulk_only=len(bk - sk),
                    common_sides=len(sk & bk), detail_lines=len({k[:-1] for k in sk}),
                    bulk_lines=len({k[:-1] for k in bk}), detail_events=int(bool(single)))
    for m in books:
        stats[m]["detail_books"] = len(books[m])
    return dict(counts=counts, unique_events=len(events), max_lag_seconds=max_lag, markets=stats)


def replay(paths):
    for path in paths:
        with gzip.open(path, "rt", encoding="utf-8") as src:
            yield json.load(src)


class CompareArchivedQuotes(unittest.TestCase):
    def setUp(self):
        self.board = dict(event_id="id", market="total_sets", provider="propline", bookmaker="one",
                          home="A", away="B", scheduled_at="2026-12-13T10:00:00+00:00", subject=None,
                          selection="Over", line=2.5, odds=1.75, captured_at="2026-12-13T09:00:00+00:00")
        self.detail = dict(self.board, captured_at="2026-12-13T09:00:01+00:00")
        self.report = dict(schema=1, rows=[self.detail, self.board], propline=dict(requests=2, error=None))

    def test_exact_identity_and_price_required(self):
        self.assertEqual(summarize([self.report])["markets"]["total_sets"]["equal"], 1)
        for field in ("bookmaker", "subject", "line", "selection", "odds", "market"):
            with self.subTest(field=field):
                variant = dict(self.detail, **{field: "different"})
                result = summarize([dict(self.report, rows=[self.board, variant])])
                data = result["markets"]["total_sets"]
                self.assertEqual(data["equal"], 0)
                self.assertEqual(data["common_sides"], int(field == "odds"))

    def test_incomplete_or_incomparable_capture_is_excluded(self):
        for field in ("home", "away", "event_id", "scheduled_at", "captured_at"):
            variant = dict(self.detail, **{field: "2026-12-13T10:00:01+00:00"})
            self.assertIsNone(split(dict(self.report, rows=[self.board, variant])))
        for calls in (dict(requests=3, error=None), dict(requests=2, error="ValueError"),
                      dict(requests=1, error=None)):
            self.assertIsNone(split(dict(self.report, propline=calls)))


if __name__ == "__main__":
    if len(sys.argv) > 1:
        print(json.dumps(summarize(replay(map(Path, sys.argv[1:]))), sort_keys=True))
    else:
        unittest.main()
