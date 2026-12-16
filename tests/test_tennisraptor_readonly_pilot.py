from datetime import date
import hashlib
from io import BytesIO
import json
from unittest import TestCase

from scripts.tennisraptor_readonly_pilot import (
    SEGMENTS, cdbindex, focused_index, focused_run, selftest,
)


def test_readonly_pilot():
    selftest()


RAW_BYTES = b"synthetic partition"
HIST_BYTES = b'{"years":{"2026":{}}}'
ASSET = "history-2026.parquet"
MANIFEST = "_tbt_bundle_manifest.json"


def digest(b):
    return hashlib.sha256(b).hexdigest()


class VPath:
    def __init__(self, files, name=""):
        self.files, self.name = files, name

    def __truediv__(self, name):
        return VPath(self.files, name)

    def is_file(self):
        return self.name in self.files

    def read_bytes(self):
        if not self.is_file():
            raise FileNotFoundError(self.name)
        return self.files[self.name]

    def read_text(self, encoding):
        return self.read_bytes().decode(encoding)

    def open(self, mode):
        assert mode == "rb"
        return BytesIO(self.read_bytes())

    def glob(self, pattern):
        assert pattern == "history-*.parquet"
        return [self / k for k in sorted(self.files)
                if k.startswith("history-") and k.endswith(".parquet")]


def cdb_row(row_id, first, second, *, group="Challenger/WTA125", stats=None):
    return {"id": row_id, "tour": "atp", "day": date(2026, 12, 9),
            "group": group, "winner": "p1",
            "p": (("p1", first), ("p2", second)),
            "st": {"p1_games_won": 12, "p2_games_won": 8, **(stats or {})}}


def listing(row_id, first, second, **other):
    return {"id": row_id, "date": "2026-12-09",
            "winner": {"name": first}, "loser": {"name": second},
            "score": "6-4 6-4", **other}


def test_focused_snapshot_integrity_and_missing_gate():
    manifest = json.dumps({"files": {
        ASSET: {"sha256": digest(RAW_BYTES)},
        "history_manifest.json": {"sha256": digest(HIST_BYTES)},
    }}).encode()
    files = {MANIFEST: manifest, ASSET: RAW_BYTES, "history_manifest.json": HIST_BYTES,
             "report": json.dumps({"schema": 1, "status": "verified",
                                   "provider_api_requests": 0,
                                   "manifest_sha256": digest(manifest)}).encode()}
    root = VPath(files)
    loads = []
    def loader(path, since):
        loads.append(since)
        return [cdb_row("good", "Ada Alpha", "Bea Beta")]
    with TestCase().assertRaises(ValueError):
        focused_index(root, None, 2026, loader)
    files[ASSET] = b"tampered"
    with TestCase().assertRaises(ValueError):
        focused_index(root, root / "report", 2026, loader)
    files[ASSET] = RAW_BYTES
    files["history-2027.parquet"] = RAW_BYTES
    with TestCase().assertRaises(ValueError):
        focused_index(root, root / "report", 2026, loader)
    del files["history-2027.parquet"]
    assert not loads
    idx, sha = focused_index(root, root / "report", 2026, loader)
    assert idx and sha == digest(manifest) and loads == [2026]


class FakeClient:
    request_count = 0
    rate_limit_remaining = 99
    def __init__(self, listed, *, wrong_id=False):
        self.listed = listed
        self.wrong_id = wrong_id
        self.calls = []
    def _get(self, path, *, params, optional_not_found):
        self.request_count += 1
        self.calls.append((path, params))
        if path == "/matches":
            return {"data": self.listed}
        return {"data": {"match_id": 999 if self.wrong_id else int(path.split("/")[2]),
                         "winner": {"aces": 2, "double_faults": 0},
                         "loser": {"aces": 1, "double_faults": 2}}}


def test_focused_queries_one_page_and_only_matched_gaps():
    a, b = "Ada Alpha", "Bea Beta"
    c, d = "Cia Charlie", "Dae Delta"
    e, f = "Eve Echo", "Fae Foxtrot"
    g, h = "Gae Gamma", "Hay Hotel"
    i, j = "Ian Indigo", "Jay Juno"
    saturated = {"p1_aces": 2, "p1_double_faults": 0, "p2_aces": 1, "p2_double_faults": 2}
    idx = cdbindex([cdb_row("good", a, b), cdb_row("full", c, d, stats=saturated),
                    cdb_row("ambiguous", e, f), cdb_row("absent", g, h),
                    cdb_row("unflagged", i, j)])
    client = FakeClient([listing(1, a, b, has_stats=True),
                         listing(2, c, d, has_stats=True),
                         listing(3, e, f, has_stats=True),
                         listing(4, e, f, has_stats=True),
                         listing(5, g, h, has_stats=False),
                         listing(6, i, j),
                         listing(7, "No Match", "Not Found")])
    result = focused_run(client, idx, "a" * 64, SEGMENTS[2], 2)
    assert result["requests"] == 3 and result["cdb_writes"] == 0 and not result["stopped"]
    assert client.calls[0] == ("/matches", {"circuit":"atp", "level":"challenger",
                                            "from":"2026-06-01", "to":"2026-12-15",
                                            "limit":30})
    assert client.calls[1:] == [("/matches/1/stats", None), ("/matches/6/stats", None)]
    assert result["totals"]["new_aces"] == 4 and result["totals"]["new_double_faults"] == 4
    assert result["totals"]["ambiguous_listing"] == 1
    assert result["totals"]["detail_unknown_has_stats"] == 1


def test_focused_missing_cohort_or_wrong_detail_never_admits_values():
    a, b = "Ada Alpha", "Bea Beta"
    client = FakeClient([listing(1, a, b)])
    wrong_cohort = cdbindex([cdb_row("not-challenger", a, b, group="ITF")])
    rep = focused_run(client, wrong_cohort, "a" * 64, SEGMENTS[2], 2)
    assert rep["totals"]["no_cohort_gaps"] == 1 and not client.calls
    client = FakeClient([listing(1, a, b)], wrong_id=True)
    rep = focused_run(client, cdbindex([cdb_row("good", a, b)]), "a" * 64, SEGMENTS[2], 1)
    assert rep["requests"] == 2 and rep["totals"]["stats_empty_or_wrong_id"] == 1
    assert rep["totals"]["new_aces"] == rep["totals"]["new_double_faults"] == 0
