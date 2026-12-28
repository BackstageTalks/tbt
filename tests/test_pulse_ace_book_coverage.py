import contextlib
from datetime import datetime, timedelta, timezone
from io import StringIO
from unittest import TestCase, mock
import tempfile
from pathlib import Path
import gzip
import json

import pulse_ace_book_coverage as coverage

NOW = datetime(2026, 12, 31, 8, tzinfo=timezone.utc)
END = NOW + timedelta(days=7)


def row(book, identifier, kind="HOME_ACES", *, players=("Synthetic Alpha", "Synthetic Beta"), seen=NOW,
        offset=180, period="FULL_TIME", league="United Cup", precise=True):
    return {"book": book, "event_id": identifier, "players": list(players), "league": league,
            "scheduled_at": (NOW + timedelta(minutes=offset)).isoformat(),
            **({"captured_at": seen.isoformat()} if precise else {}),
            "prices": [[kind, period, "HOME" if kind in ("MATCH_RESULT", "MOST_ACES") else "OVER",
                        3.5, None, 1.9]]}


def doc(*rows, at=NOW):
    return {"schema": 1, "captured_at": at.isoformat(), "price": coverage.SCHEMA, "sections": {"esa": list(rows)}}


class AceCoverageTests(TestCase):
    def measure(self, *docs):
        return coverage.measure(docs, NOW, END)

    def test_strict_book_union_and_first_observation(self):
        first = doc(row("tipsport", "A"), row("fortuna-sk", "B", players=("Synthetic Beta", "Synthetic Alpha")),
                    row("nike-sk", "C", kind="MOST_ACES"), row("tipsport", "A", kind="MOST_ACES"))
        later = doc(row("tipsport", "A", seen=NOW + timedelta(minutes=30)), at=NOW + timedelta(minutes=30))
        result = self.measure(first, later)
        vals = result["by_book_and_tour"]["tipsport"]["United Cup"]["player_aces"]
        self.assertEqual((vals["matches"], vals["lead_minutes_median"], vals["at_least_120m"]), (1, 180, 1))
        union = result["book_pair_union_bounds"]["tipsport+fortuna-sk"]["United Cup"]["player_aces"]
        self.assertEqual(union, {"strict_corroborated_overlap": 1, "union_min_possible": 1,
                                 "union_max_after_strict_overlap": 1, "exact_union_measured": False})
        self.assertEqual(result["distinct_archive_times_per_utc_day"], {"2026-12-31": 2})
        for forbidden in ("Synthetic Alpha", '"A"', "1.9"):
            self.assertNotIn(forbidden, json.dumps(result))

    def test_ambiguous_pairs_not_greedily_consumed(self):
        result = self.measure(doc(row("tipsport", "A"), row("tipsport", "B"), row("fortuna-sk", "C")))
        union = result["book_pair_union_bounds"]["tipsport+fortuna-sk"]["United Cup"]["player_aces"]
        self.assertEqual(union["strict_corroborated_overlap"], 0)
        self.assertEqual((union["union_min_possible"], union["union_max_after_strict_overlap"]), (2, 3))

    def test_native_id_conflict_and_bad_period(self):
        result = self.measure(doc(row("tipsport", "A"), row("tipsport", "A", players=("New Gamma", "New Delta")),
                                  row("tipsport", "B", period="FIRST_SET")))
        self.assertEqual(result["archive_counts"]["conflicting_native_events"], 1)
        self.assertEqual(result["by_book_and_tour"]["tipsport"]["United Cup"]["player_aces"]["matches"], 0)

    def test_document_end_time_disclosed(self):
        result = self.measure(doc(row("nike-sk", "A", kind="HOME_DOUBLE_FAULTS", precise=False)))
        vals = result["by_book_and_tour"]["nike-sk"]["United Cup"]["double_faults"]
        self.assertEqual((vals["archive_end_capture"], vals["per_event_capture"]), (1, 0))

    def test_off_does_not_read_any_file_and_real_cli_gzip(self):
        with mock.patch.object(coverage, "read_documents") as read, contextlib.redirect_stdout(StringIO()) as out:
            coverage.main(["not-existing.json"])
            read.assert_not_called()
            self.assertEqual(out.getvalue(), "")
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "synthetic.json.gz"
            path.write_bytes(gzip.compress(json.dumps(doc(row("nike-sk", "A"))).encode()))
            with contextlib.redirect_stdout(StringIO()) as out:
                coverage.main(["--measure", "--from-utc", NOW.isoformat(), "--to-utc", END.isoformat(), str(path)])
            result = json.loads(out.getvalue())
            self.assertEqual(result["archive_counts"]["archives"], 1)
            self.assertNotIn(str(path), out.getvalue())

    def test_no_archives_not_measured(self):
        self.assertEqual(self.measure(None)["status"], "NOT_MEASURED")
