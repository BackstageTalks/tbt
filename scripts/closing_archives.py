"""Read-only, pinned inputs to private closing receipts. No provider requests."""
from __future__ import annotations

import base64
from collections import defaultdict
from datetime import datetime, timedelta, timezone
import gzip
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
from urllib.parse import quote

from closing_receipts import ROOT, stamp
from issued_replay_aggregate import PREFIX, get, private_head
from propline_evening_odds import DFS, _price

UTC = timezone.utc
PROP = "research/propline-odds-snapshots"
PILOT = "research/propline_clv"
PULSE = "research/tennis-jobs/pages"
CLV = ROOT + "/clv"
PULSE_FILE = re.compile(r"(\d{4}-\d\d-\d\d-\d{6})-pulse-sk\.json\.gz")
MAX_BYTES = 2_000_000


def _unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("Duplicate archive key")
        result[key] = value
    return result


def _decode(raw, oid):
    if (len(raw) > MAX_BYTES or hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest() != oid):
        raise ValueError("Archive blob not verified")
    with gzip.GzipFile(fileobj=BytesIO(raw)) as stream:
        expanded = stream.read(16 * MAX_BYTES + 1)
        if len(expanded) > 16 * MAX_BYTES:
            raise ValueError("Archive document too large")
    doc = json.loads(expanded, object_pairs_hook=_unique)
    if not isinstance(doc, dict):
        raise ValueError("Invalid archive")
    return doc


class Archives:
    """One immutable private tree. Share verified blobs between overlapping batches."""

    def __init__(self, cache=None, *, root=None, commit=None, pulse_manifest=None):
        self.cache = {} if cache is None else cache
        self.root = root
        self.pulse_manifest = pulse_manifest
        self.pulse_observed = defaultdict(set)
        if root is None:
            self.sha = private_head()  # checks private repo, visibility, name and main
            tree = get(f"{PREFIX}/git/trees/{self.sha}?recursive=1")
            if tree.get("truncated") is not False:
                raise ValueError("Incomplete private tree")
            self.files = {item["path"]: item["sha"] for item in tree["tree"]
                          if item["type"] == "blob" and item["mode"] == "100644"}
        else:
            if not re.fullmatch(r"[a-f0-9]{40}", commit or ""):
                raise ValueError("Pin the private tree for local replay")
            self.sha = commit
            listing = subprocess.check_output(
                ["git", "-C", str(root), "ls-tree", "-r", "-z", commit, "--",
                 ROOT, PROP, PULSE, PILOT], stderr=subprocess.DEVNULL)
            self.files = {}
            for entry in listing.split(b"\0"):
                if entry.startswith(b"100644 blob "):
                    meta, path = entry.split(b"\t", 1)
                    self.files[path.decode()] = meta.split()[-1].decode()
        self.by_folder = defaultdict(list)
        for path in sorted(self.files):
            folder, _, name = path.rpartition("/")
            self.by_folder[folder].append(name)

    def read(self, path):
        oid = self.files[path]
        key = ("verified-gzip", oid)
        if key not in self.cache:
            if self.root is not None:
                raw = (self.root / path).read_bytes()
            else:
                item = get(f"{PREFIX}/git/blobs/{oid}")
                if item.get("encoding") != "base64" or item.get("size", MAX_BYTES + 1) > MAX_BYTES:
                    raise ValueError("Private blob not readable")
                raw = base64.b64decode(item["content"], validate=False)
            # Bound decoded documents retained per run; each archive remains hash checked.
            active = [k for k in self.cache if isinstance(k, tuple) and k[0] == "verified-gzip"]
            if len(active) >= 16:
                self.cache.pop(active[0], None)
            self.cache[key] = _decode(raw, oid)
        return self.cache[key]

    def pulse_end(self, path, board):
        """Independent upper bound, plus one second for Git's clock precision."""
        oid = self.files[path]
        key = ("pulse-end", oid, path)
        if key not in self.cache:
            if self.root is not None:
                item = self.pulse_manifest[Path(path).name]
                if (item["path"] != path or item["blob"] != oid
                        or item["captured_at"] != board["captured_at"]
                        or not re.fullmatch(r"[a-f0-9]{40}", item["commit"])
                        or item["sha256"] != hashlib.sha256((self.root / path).read_bytes()).hexdigest()):
                    raise ValueError("Pulse completion pin mismatch")
                end = stamp(item["completed_at"])
            else:
                history = get(f"{PREFIX}/commits?sha={self.sha}&path={quote(path, safe='')}&per_page=2")
                if len(history) != 1:
                    raise ValueError("Pulse evidence must be create-only")
                end = stamp(history[0]["commit"]["committer"]["date"])
            if not end:
                raise ValueError("Invalid Pulse completion clock")
            self.cache[key] = end + timedelta(seconds=1)
        return self.cache[key]

    def pulse(self, first, last):
        from pulse_sk_clv import archive_quotes
        for name in self.by_folder[PULSE]:
            match = PULSE_FILE.fullmatch(name)
            if not match:
                continue
            begin = datetime.strptime(match[1], "%Y-%m-%d-%H%M%S").replace(tzinfo=UTC)
            if not first - timedelta(hours=1) <= begin < last:
                continue
            path = f"{PULSE}/{name}"
            board = self.read(path)
            captured = stamp(board["captured_at"])
            end = self.pulse_end(path, board)
            if not captured or not begin <= captured <= end <= begin + timedelta(hours=1):
                raise ValueError("Inconsistent Pulse bounds")
            from pulse_sk_clv import BOOKS
            for book, status in (board.get("coverage") or {}).items():
                if book in BOOKS and status == "ok":
                    self.pulse_observed[BOOKS[book]].add(end)
            # A merged compact board may carry old rows. Read only the original
            # fresh pages. A per-event observation takes precedence over scan end.
            for section in ("vitaz", "sety", "gemy"):
                for event in board["sections"].get(section, []):
                    individual = stamp(event.get("captured_at"))
                    if "captured_at" in event and not (individual and begin <= individual <= captured):
                        continue
                    one = {**board, "captured_at": (individual or captured).isoformat(),
                           "sections": {section: [event]}}
                    for row in archive_quotes(one, end):
                        row["requested_at"] = individual or begin
                        row["per_event"] = bool(individual)
                        row["archive_source"] = "pulse"
                        yield row

    def legacy(self, first, last):
        for day in days(first, last):
            folder = ROOT + day.strftime("/%Y/%m/%d")
            for name in self.by_folder[folder]:
                if not re.fullmatch(r"(?:[01]\d|2[0-3])(?:00|30)(?:\.timed-\d{6})?\.json\.gz", name):
                    continue
                slot = day.replace(hour=int(name[:2]), minute=int(name[2:4]))
                if slot > last or slot + timedelta(minutes=30) <= first:
                    continue
                doc = self.read(f"{folder}/{name}")
                if stamp(doc["slot"]) != slot:
                    raise ValueError("Wrong legacy board slot")
                for row in doc["rows"]:
                    seen = stamp(row.get("captured_at"))
                    if seen and slot <= seen < slot + timedelta(minutes=30) and first <= seen <= last:
                        yield {**row, "archive_source": "board"}

    def hourly(self, first, last):
        for day in days(first, last):
            folder = f"{PROP}/{day.date()}"
            for name in self.by_folder[folder]:
                if not re.fullmatch(r"(?:[01]\d|2[0-3])-\d+-\d+\.json\.gz", name):
                    continue
                hour = day.replace(hour=int(name[:2]))
                # Runs may start late, continue past the nominal UTC hour.
                if hour <= last and hour + timedelta(hours=2) > first:
                    yield self.read(f"{folder}/{name}")

    def actual(self, now):
        """Latest attested runtime buffer only. No claim of historical admission."""
        from actual_start_archive import archive_path, validate
        for day in reversed(list(days(now - timedelta(days=1), now))):
            folder = f"{CLV}/actual-start/v1/{day:%Y/%m/%d}"
            for name in reversed(self.by_folder[folder]):
                if not re.fullmatch(r"\d{12}-[a-f0-9]{64}\.json\.gz", name):
                    continue
                if day.replace(hour=int(name[:2]), minute=int(name[2:4])) > now:
                    continue
                path = f"{folder}/{name}"
                record = self.read(path)
                updated, checked = validate(record)
                if archive_path(record) != path:
                    raise ValueError("Unbound actual-start record")
                if updated <= checked <= now:
                    return record["receipts"]
        return {}


def days(first, last):
    cursor = first.astimezone(UTC).replace(hour=0, minute=0, second=0, microsecond=0)
    while cursor <= last:
        yield cursor
        cursor += timedelta(days=1)


def prop_frames(doc, wanted, first, last):
    """Replay successful full boards atomically. Every confirmed tick, even
    one without a price change, re-observes the live set. Null deletes a quote.
    Do not carry state across files or infer an observation from a failed tick.
    """
    if doc.get("schema") != 1 or not isinstance(doc.get("events"), dict):
        raise ValueError("Unknown board format")
    ticks = {}
    for tick in doc["snapshots"]:
        if tick.get("ok") is not True:
            continue
        seen, asked = stamp(tick.get("at")), stamp(tick.get("requested_at"))
        if not asked or not seen or asked > seen or seen in ticks:
            raise ValueError("Unverified board clock")
        ticks[seen] = asked
    changes = defaultdict(dict)
    for part in ("base", "changes"):
        for row in doc[part]:
            if not isinstance(row, list) or len(row) not in (7, 8):
                raise ValueError("Invalid quote row")
            eid, book, market, side, line, raw, at = row[:7]
            if eid not in wanted or market not in ("h2h", "player_aces", "total_sets"):
                continue
            seen = stamp(at)
            if seen not in ticks or eid not in doc["events"]:
                raise ValueError("Unwitnessed board change")
            if not book or book.casefold() in DFS:
                continue
            key = (eid, book, market, side, line, row[7] if len(row) == 8 else None)
            if key in changes[seen]:
                raise ValueError("Duplicate quote in same observation")
            changes[seen][key] = _price(raw) if raw is not None else None
    active = {}
    for seen, asked in sorted(ticks.items()):
        if seen > last:
            break
        for key, odds in changes[seen].items():
            if odds is None:
                active.pop(key, None)
            else:
                active[key] = odds
        if seen < first:
            continue
        rows = []
        for (eid, book, market, side, line, subject), odds in active.items():
            meta = doc["events"][eid]
            start = stamp(meta.get("commence_time"))
            if not start or seen >= start:
                continue
            try:
                line_value = None if line is None else float(line)
            except (TypeError, ValueError, OverflowError):
                continue
            rows.append(dict(provider="propline", event_id=eid, bookmaker=book,
                             market=market, home=meta.get("home_team"), away=meta.get("away_team"),
                             selection=side, line=line_value, subject=subject, odds=odds,
                             requested_at=asked, captured_at=seen, completed_at=seen,
                             scheduled_at=start, archive_source="hourly"))
        yield seen, rows
