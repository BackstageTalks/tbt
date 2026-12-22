"""Match-winner odds movement from the private PropLine odds snapshots.

Read-only presentation enrichment for the serving feed. It never changes a
pick, a probability, an issued price or the KPI inputs: it only attaches a
``market_movement`` series (one exact PropLine event and one bookmaker) that
the web already renders (``renderMatchMarketTrend``).

Snapshot files: ``research/propline-odds-snapshots/<UTC day>/<HH>-<run>.json.gz``
in the private data repository (see ``scripts/propline_odds_snapshot.py``).
"""
from __future__ import annotations

import base64
import gzip
import json
import os
import re
import subprocess
import tempfile
import unicodedata
import urllib.error
import urllib.request
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = "research/propline-odds-snapshots"
BOOK_PREFERENCE = ("pinnacle", "betfair_ex_eu", "bet365", "williamhill", "unibet", "draftkings", "fanduel")
MAX_POINTS = 24
PROVIDER = "propline_snapshot"
MATCH_TOLERANCE = timedelta(hours=2)


def _name(value) -> str:
    text = unicodedata.normalize("NFKD", str(value or "")).encode("ascii", "ignore").decode().lower()
    return " ".join(re.sub(r"[^a-z ]", " ", text).split())


def _when(value):
    if not value:
        return None
    try:
        stamp = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=timezone.utc)


def american_to_decimal(price):
    try:
        value = float(price)
    except (TypeError, ValueError):
        return None
    if value >= 100:
        return round(1 + value / 100, 4)
    if value <= -100:
        return round(1 + 100 / -value, 4)
    if 1 < value < 100:  # already decimal
        return round(value, 4)
    return None


def _github_get(repo: str, path: str, token: str, raw: bool):
    req = urllib.request.Request(
        f"https://api.github.com/repos/{repo}/contents/{path}",
        headers={"Authorization": "Bearer " + token,
                 "Accept": "application/vnd.github.raw" if raw else "application/vnd.github+json",
                 "X-GitHub-Api-Version": "2022-11-28"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return resp.read() if raw else json.load(resp)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            return None
        raise


def _git_snapshots(repo: str, token: str, days) -> list[dict]:
    """All files in one Git fetch, which does not use the hourly REST allowance."""
    auth = base64.b64encode(f"x-access-token:{token}".encode()).decode()
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_COUNT": "1",
           "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader",
           "GIT_CONFIG_VALUE_0": "AUTHORIZATION: basic " + auth}  # never in the arguments
    with tempfile.TemporaryDirectory() as tmp:
        for args in (["clone", "-q", "--depth=1", "--filter=blob:none", "--no-checkout",
                      f"https://github.com/{repo}", tmp],
                     ["-C", tmp, "sparse-checkout", "set", "--no-cone", *(f"/{ROOT}/{day}/" for day in days)],
                     ["-C", tmp, "checkout", "-q"]):
            subprocess.run(["git", *args], env=env, check=True, timeout=90, capture_output=True)
        return [json.loads(gzip.decompress(path.read_bytes()))
                for path in sorted(Path(tmp, ROOT).glob("*/*.json.gz"))]


def load_snapshots(repo: str, token: str, days) -> list[dict]:
    try:
        files = _git_snapshots(repo, token, days)
        if files:
            return files
    except (OSError, ValueError, EOFError, subprocess.SubprocessError) as exc:
        print("PropLine odds movement: Git fetch unavailable, reading over REST:", type(exc).__name__)
    files = []
    for day in days:
        listing = _github_get(repo, f"{ROOT}/{day}", token, raw=False) or []
        for entry in listing:
            name = entry.get("name") or ""
            if name.endswith(".json.gz"):
                blob = _github_get(repo, f"{ROOT}/{day}/{name}", token, raw=True)
                if blob:
                    files.append(json.loads(gzip.decompress(blob)))
    return files


def build_series(snapshots: list[dict]):
    """{event_id: {"meta": {...}, "books": {book: {player_name: [(t, dec|None)]}}}}

    Each file's ``base`` is a full state: a quote active before but absent
    from the next base is treated as withdrawn at that base time.
    """
    events: dict[str, dict] = {}
    active: set = set()
    def _start(snap):
        return _when(snap.get("started_at_utc")) or datetime.min.replace(tzinfo=timezone.utc)
    for snap in sorted(snapshots, key=_start):
        for eid, meta in (snap.get("events") or {}).items():
            events.setdefault(str(eid), {"meta": meta, "books": defaultdict(lambda: defaultdict(list))})
        base = [r for r in snap.get("base") or [] if isinstance(r, list) and len(r) >= 7
                and r[2] == "h2h" and r[4] is None]
        base_keys = {(str(r[0]), str(r[1]), str(r[3])) for r in base if r[5] is not None}
        base_time = min((_when(r[6]) for r in base if _when(r[6])), default=None)
        if base_time:
            for eid, book, player in active - base_keys:
                if eid in events:
                    events[eid]["books"][book][player].append((base_time, None))
            active = set()
        for row in base + list(snap.get("changes") or []):
            if not isinstance(row, list) or len(row) < 7 or row[2] != "h2h" or row[4] is not None:
                continue
            eid, book, _market, player, _point, price, seen = row[:7]
            dec = american_to_decimal(price)  # None = withdrawn quote
            stamp = _when(seen)
            if stamp is None or str(eid) not in events:
                continue
            key = (str(eid), str(book), str(player))
            (active.add if dec else active.discard)(key)
            events[str(eid)]["books"][str(book)][str(player)].append((stamp, dec))
    return events


def _timeline(side_a, side_b, cutoff):
    side_a = [(t, v) for t, v in side_a]
    side_b = [(t, v) for t, v in side_b]
    """Merge both sides into points where both prices are known, before cutoff."""
    marks = sorted({t for t, _ in side_a} | {t for t, _ in side_b})
    a = sorted(side_a, key=lambda x: x[0])
    b = sorted(side_b, key=lambda x: x[0])
    out, ia, ib, pa, pb = [], 0, 0, None, None
    for t in marks:
        if t >= cutoff:
            break
        while ia < len(a) and a[ia][0] <= t:
            pa = a[ia][1]; ia += 1
        while ib < len(b) and b[ib][0] <= t:
            pb = b[ib][1]; ib += 1
        if pa and pb and (not out or out[-1][1] != pa or out[-1][2] != pb):
            out.append((t, pa, pb))
    if len(out) > MAX_POINTS:  # keep first, last and evenly spaced points
        step = (len(out) - 1) / (MAX_POINTS - 1)
        out = [out[round(i * step)] for i in range(MAX_POINTS)]
    return out


def match_rows(rows: list[dict], events: dict):
    index = defaultdict(list)
    for eid, item in events.items():
        meta = item["meta"]
        if meta.get("doubles"):
            continue
        pair = frozenset((_name(meta.get("home_team")), _name(meta.get("away_team"))))
        start = _when(meta.get("commence_time"))
        if len(pair) == 2 and start:
            index[pair].append((eid, start))
    found, used = {}, defaultdict(int)
    for row in rows:
        p1, p2 = (row.get("player1") or {}), (row.get("player2") or {})
        pair = frozenset((_name(p1.get("name")), _name(p2.get("name"))))
        start = _when(row.get("scheduled_at"))
        if len(pair) != 2 or not start:
            continue
        cands = [eid for eid, when in index.get(pair, []) if abs(when - start) <= MATCH_TOLERANCE]
        if len(cands) == 1:
            found[id(row)] = cands[0]
            used[cands[0]] += 1
    return {k: v for k, v in found.items() if used[v] == 1}


def movement_for(row: dict, item: dict):
    p1, p2 = (row.get("player1") or {}), (row.get("player2") or {})
    n1, n2 = _name(p1.get("name")), _name(p2.get("name"))
    starts = [_when(row.get(k)) for k in ("scheduled_at", "actual_started_at", "runtime_actual_started_at")]
    starts.append(_when(item["meta"].get("commence_time")))
    starts = [s for s in starts if s]
    start = min(starts) if starts else None
    if not start:
        return None
    usable = {}
    for name, sides in item["books"].items():
        keyed = {_name(p): pts for p, pts in sides.items()}
        if keyed.get(n1) and keyed.get(n2):
            pts = _timeline(keyed[n1], keyed[n2], start)
            if pts:
                usable[name] = pts
    if not usable:
        return None
    book = next((b for b in BOOK_PREFERENCE if b in usable), None) or max(usable, key=lambda b: len(usable[b]))
    points = usable[book]
    cutoff = start.isoformat()
    history = []
    for t, o1, o2 in points:
        stamp = t.isoformat()
        # Snapshot receipt time only; PropLine's own update clock is not stored,
        # so this is labelled as a snapshot series, never a verified source time.
        history.append({"captured_at": stamp, "observed_at": stamp,
                        "scheduled_cutoff_at": cutoff, "odds1": o1, "odds2": o2,
                        "market": "h2h", "provider": PROVIDER, "bookmaker": book})
    pick = str(row.get("winner_id") or "")
    side = 1 if pick and pick == str(p1.get("id")) else 2 if pick and pick == str(p2.get("id")) else 0
    first, last = points[0], points[-1]
    summary = {}
    if side:
        o_first, o_last = first[side], last[side]
        summary = {"pick_open_odds": o_first, "pick_latest_odds": o_last,
                   "pick_change_pct": round((o_last / o_first - 1) * 100, 1)}
    return {"provider": PROVIDER, "timestamp_basis": "snapshot_receipt", "bookmaker": book, "market": "h2h",
            "exact_event_id_used": True, "source_event_id": None,
            "history": history, **summary}


def attach_propline_movement(payload: dict, repo: str, token: str, now=None) -> dict:
    """Attach movement to upcoming rows and recent results. Never raises."""
    report = {"files": 0, "events": 0, "rows": 0, "matched": 0, "attached": 0}
    try:
        now = now or datetime.now(timezone.utc)
        days = [(now - timedelta(days=d)).date().isoformat() for d in (2, 1, 0)]
        snaps = load_snapshots(repo, token, days)
        report["files"] = len(snaps)
        events = build_series(snaps)
        report["events"] = len(events)
        horizon = now - timedelta(days=2)
        rows = [r for r in payload.get("upcoming") or [] if isinstance(r, dict)]
        rows += [r for r in payload.get("results") or []
                 if isinstance(r, dict) and (_when(r.get("scheduled_at")) or horizon) > horizon]
        report["rows"] = len(rows)
        matched = match_rows(rows, events)
        report["matched"] = len(matched)
        by_event = {}
        for row in rows:
            eid = matched.get(id(row))
            if not eid:
                continue
            movement = movement_for(row, events[eid])
            if movement:
                movement["source_event_id"] = eid
                row["market_movement"] = movement
                report["attached"] += 1
                if row.get("event_id"):
                    by_event[str(row["event_id"])] = (row, movement)
        # Published section rows are separate objects (TOP/VALUE/PRIME/...);
        # give them the same series by canonical event identity and pick side.
        sections = 0
        for key, value in payload.items():
            if key in ("upcoming", "results") or not isinstance(value, list):
                continue
            for card in value:
                if not isinstance(card, dict) or card.get("market_movement"):
                    continue
                hit = by_event.get(str(card.get("event_id") or ""))
                if not hit:
                    continue
                base, movement = hit
                card_movement = dict(movement)
                pick = str(card.get("winner_id") or "")
                if pick != str(base.get("winner_id") or ""):
                    for k in ("pick_open_odds", "pick_latest_odds", "pick_change_pct"):
                        card_movement.pop(k, None)
                card["market_movement"] = card_movement
                sections += 1
        report["section_rows"] = sections
    except Exception as exc:  # presentation only: never block a deploy
        report["error"] = type(exc).__name__
    payload.setdefault("market_movement_report", report)
    payload["market_movement_report"] = report
    return payload


if __name__ == "__main__":  # offline check: python -m tbt.services.propline_movement feed.json
    import sys
    feed = json.load(open(sys.argv[1], encoding="utf-8"))
    out = attach_propline_movement(feed, os.environ.get("TBT_DATA_REPOSITORY", "BackstageTalks/tbt-data"),
                                   os.environ["GH_TOKEN"])
    print(json.dumps(out["market_movement_report"]))
