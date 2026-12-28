"""D5 natural Pulse stored-collection hook; no paid calls, no public feed writes."""
from datetime import timedelta, timezone
from hashlib import sha256
import base64
import gzip
import json
import os
import re
import subprocess
from urllib.parse import quote

from sk_lag_v1 import enabled, evaluate, publish_private, stamp, _identity
from tennis_state import REPO, ROOT, blob_sha

PROP = "research/propline-odds-snapshots"
TAG = "tbt-predictions-v1"
FEED = "feed.json"
MANIFEST = "_tbt_bundle_manifest.json"
MAX_FEED = 64 * 1024 * 1024
MAX_BLOB = 2_000_000
MAX_FILES = 24


class Hold(Exception):
    pass


def _get(api, path, *, missing=False):
    code, obj = api("GET", path)
    if code == 404 and missing:
        return None
    if code != 200:
        raise Hold("private_read_unavailable")
    return obj


def _repo(api):
    info = _get(api, "")
    return (info.get("full_name") == REPO and info.get("private") is True
            and info.get("visibility") == "private" and info.get("default_branch") == "main")


def _pin(api):
    if not _repo(api):
        raise Hold("private_repository_unverified")
    pin = _get(api, "/commits/main").get("sha")
    if not isinstance(pin, str) or not re.fullmatch(r"[a-f0-9]{40}", pin):
        raise Hold("private_tree_unverified")
    return pin


def _blob(api, oid):
    if not isinstance(oid, str) or not re.fullmatch(r"[a-f0-9]{40}", oid):
        raise Hold("archive_blob_unverified")
    doc = _get(api, "/git/blobs/" + oid)
    if (doc.get("sha") != oid or doc.get("encoding") != "base64"
            or type(doc.get("size")) is not int or not 0 < doc["size"] <= MAX_BLOB):
        raise Hold("archive_blob_unverified")
    raw = base64.b64decode(doc["content"])
    if len(raw) != doc["size"] or blob_sha(raw) != oid:
        raise Hold("archive_blob_unverified")
    # Use A2's bounded exact-gzip parser and duplicate-key validation.
    from closing_archives import _decode
    return _decode(raw, oid)


def _path_item(api, path, pin):
    item = _get(api, "/contents/" + quote(path, safe="/") + "?ref=" + pin)
    if not isinstance(item, dict) or item.get("path") != path or item.get("type") != "file":
        raise Hold("sk_archive_unverified")
    return item


def _release_inventory(api):
    release = _get(api, "/releases/tags/" + TAG)
    if release.get("tag_name") != TAG or not isinstance(release.get("assets"), list):
        raise Hold("prediction_feed_unverified")
    entries = release["assets"]
    if any(str(e.get("name", "")).startswith(("blinq-candidate-", "blinq-rollback-", "blinq-txn-"))
           for e in entries if isinstance(e, dict)):
        raise Hold("prediction_feed_transaction")
    chosen = {}
    for entry in entries:
        name = entry.get("name")
        if name not in {FEED, MANIFEST}:
            continue
        if name in chosen or entry.get("state") != "uploaded" or type(entry.get("id")) is not int:
            raise Hold("prediction_feed_unverified")
        size, digest = entry.get("size"), entry.get("digest")
        if (type(size) is not int or not 0 < size <= (MAX_FEED if name == FEED else 200_000)
                or not isinstance(digest, str) or not re.fullmatch(r"sha256:[a-f0-9]{64}", digest)):
            raise Hold("prediction_feed_unverified")
        chosen[name] = (entry["id"], size, digest[7:])
    if set(chosen) != {FEED, MANIFEST}:
        raise Hold("prediction_feed_missing")
    return chosen


def asset_bytes(asset_id, size):
    """Existing private release, no data provider; explicit token, bounded read."""
    token = os.environ.get("TBT_DATA_GH_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        raise Hold("private_token_unavailable")
    env = {**os.environ, "GH_TOKEN": token}
    proc = subprocess.Popen(
        ["gh", "api", "--hostname", "github.com", "-H", "Accept: application/octet-stream",
         f"repos/{REPO}/releases/assets/{asset_id}"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)
    try:
        # Metadata size is bounded; actual child is additionally constrained by
        # exact size/hash and a timeout. No output ever goes to the public log.
        data, _ = proc.communicate(timeout=40)
        if proc.returncode or len(data) != size:
            raise Hold("prediction_feed_unavailable")
        return data
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.communicate()
        raise Hold("prediction_feed_unavailable") from None


def _feed(api, reader, now):
    inv = _release_inventory(api)
    data = {}
    for name in (MANIFEST, FEED):
        asset_id, size, digest = inv[name]
        raw = reader(asset_id, size)
        if len(raw) != size or sha256(raw).hexdigest() != digest:
            raise Hold("prediction_feed_checksum")
        data[name] = raw
    if _release_inventory(api) != inv:
        raise Hold("prediction_feed_moved")
    meta = json.loads(data[MANIFEST])
    expected = (meta.get("files") or {}).get(FEED) or {}
    if (meta.get("schema") != 1 or expected.get("bytes") != len(data[FEED])
            or expected.get("sha256") != sha256(data[FEED]).hexdigest()):
        raise Hold("prediction_feed_manifest")
    feed = json.loads(data[FEED])
    generated = stamp(feed.get("generated_at"))
    if (feed.get("ready") is not True or not generated
            or not timedelta(0) <= now - generated <= timedelta(hours=6)
            or not isinstance(feed.get("upcoming"), list)):
        raise Hold("prediction_feed_stale")
    return [c for c in feed["upcoming"] if isinstance(c, dict) and _identity(c)
            and not c.get("result") and not c.get("excluded_reason")
            and not c.get("settlement_quarantine")]


def _foreign(api, pin, lower, upper, clock):
    days = {lower.date(), upper.date()}
    entries = []
    for day in sorted(days):
        folder = f"{PROP}/{day}"
        items = _get(api, "/contents/" + folder + "?ref=" + pin, missing=True)
        if items is None:
            continue
        if not isinstance(items, list):
            raise Hold("foreign_archive_inventory")
        for item in items:
            name = item.get("name", "")
            match = re.fullmatch(r"((?:[01]\d|2[0-3]))-\d+-\d+\.json\.gz", name)
            if not match or item.get("type") != "file" or item.get("path") != f"{folder}/{name}":
                continue
            hour = lower.replace(year=day.year, month=day.month, day=day.day,
                                 hour=int(match[1]), minute=0, second=0, microsecond=0)
            if hour <= upper and hour + timedelta(hours=2) > lower:
                entries.append(item)
    if not entries:
        raise Hold("foreign_archive_missing")
    if len(entries) > MAX_FILES:
        raise Hold("foreign_archive_inventory_bound")
    returned = []
    for item in entries:
        doc = _blob(api, item["sha"])
        # Successful read of exact pinned data is proof it is available NOW,
        # not at some earlier capture. Decision is taken only after all reads.
        observed = stamp(clock())
        if not observed:
            raise Hold("foreign_availability_unverified")
        returned.append((doc, observed))
    return returned


def _sink(state, path, record):
    """Create only. Existing same-event files are immutable, even on retry."""
    remote = "/contents/" + path
    raw = json.dumps(record, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()
    existing = _get(state.api, remote, missing=True)
    if existing is not None:
        return False
    try:
        state._put(remote, raw, "research: private SK lag signal [skip ci]")
    except Exception:
        if _get(state.api, remote, missing=True) is not None:
            return False
        raise
    return True


def after_archive(state, name, board, *, clock, reader=asset_bytes):
    """Invoked only after existing collection archive succeeded. OFF makes no
    additional reads, imports, network, or writes. All reports contain counts.
    """
    if not enabled():
        return {"status": "disabled"}
    try:
        from closing_archives import prop_frames
        from closing_observations import pairs
        from pulse_sk_clv import archive_quotes
        start = stamp(clock())
        if not start:
            raise Hold("decision_clock_unverified")
        pin = _pin(state.api)
        path = f"{ROOT}/{name}.json.gz"
        item = _path_item(state.api, path, pin)
        expected = gzip.compress(json.dumps(board, sort_keys=True, separators=(",", ":")).encode(), mtime=0)
        if item.get("sha") != blob_sha(expected):
            raise Hold("sk_archive_blob_mismatch")
        pinned = _blob(state.api, item["sha"])
        completed = stamp(clock())
        if not completed or completed < start or pinned != board:
            raise Hold("sk_archive_unverified")
        sk = []
        for section in ("vitaz",):
            for event in pinned.get("sections", {}).get(section, []):
                captured = stamp(event.get("captured_at"))
                if not captured or not timedelta(0) <= completed - captured <= timedelta(hours=1):
                    continue
                single = {**pinned, "captured_at": captured.isoformat(), "sections": {section: [event]}}
                for row in archive_quotes(single, completed):
                    sk.append({**row, "requested_at": captured, "archive_source": "pulse"})
        sk = pairs(sk)
        if not sk:
            raise Hold("sk_verified_pair_missing")
        cards = _feed(state.api, reader, completed)
        if not cards:
            raise Hold("canonical_fixture_missing")
        docs = _foreign(state.api, pin, completed - timedelta(hours=7), completed, clock)
        identity = {(tuple(sorted(k[2])), k[3]) for c in cards if (k := _identity(c))}
        frames = []
        for doc, observed in docs:
            wanted = {eid for eid, m in doc.get("events", {}).items()
                      if (tuple(sorted((str(m.get("home_team") or ""), str(m.get("away_team") or "")))),
                          stamp(m.get("commence_time"))) in identity and m.get("doubles") is not True}
            for at, observations in prop_frames(doc, wanted, completed-timedelta(hours=7), completed):
                if at <= observed and (matched := pairs(observations)):
                    frames.append({"captured_at": at, "available_at": observed, "pairs": matched})
        if not frames:
            raise Hold("foreign_verified_pair_missing")
        decision = stamp(clock())
        if not decision or not timedelta(0) <= decision - start <= timedelta(minutes=5):
            raise Hold("decision_clock_stale")
        rows, stats = evaluate(cards, sk, frames, decision=decision)
        if not rows:
            return {"status": "hold", "reason": "no_eligible_quoted_signal", **stats, "added": 0}
        result = publish_private(rows, repo=REPO, is_private=lambda: _repo(state.api),
                                 put_if_absent=lambda p, r: _sink(state, p, r))
        return {"status": result["status"], **stats, "added": result["added"]}
    except Hold as exc:
        return {"status": "hold", "reason": exc.args[0], "added": 0}
    except ImportError:
        return {"status": "hold", "reason": "a2_archive_reader_missing", "added": 0}
    except Exception:
        return {"status": "hold", "reason": "private_evidence_unavailable", "added": 0}
