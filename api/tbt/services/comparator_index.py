"""Compact, read-only serving index for canonical Match Comparator predictions.

Generated during deployment *only* from the verified release snapshot. The
portable champion, player states, H2H and source lineage stay identical; each
request loads only two canonical players' feature states. No training or
provider calls in the public runtime.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
import sqlite3
import zlib
from typing import Mapping

from ..data.player_identity import comparator_name_key


INDEX_SCHEMA = 4
# Every feature_state key except the per-player / per-pair tables is stored
# verbatim in a small header, so FeatureBuilder.from_state sees the same
# flags and quality baselines as the full artifact (#2061).
_FEATURE_STATE_TABLES = frozenset({"players", "h2h", "surface_h2h"})
H2H_BUCKETS = 256


def _pair_bucket(left: str, right: str) -> int:
    # Symmetric deterministic partition. A request reads only one compressed
    # bucket, including both historical orientations and every surface.
    pair = "\\x1f".join(sorted((str(left), str(right))))
    return hashlib.sha256(pair.encode("utf-8")).digest()[0]


class ComparatorIndexError(ValueError):
    pass


def _encode(value: object) -> bytes:
    return zlib.compress(json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8"), level=6)


def _decode(raw: bytes):
    return json.loads(zlib.decompress(raw).decode("utf-8"))


INDEX_ASSET = "comparator-serving.sqlite3"


def file_digest(path):
    with Path(path).open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def cache_serving_index(artifact, directory):
    path = Path(directory) / INDEX_ASSET
    report = build_comparator_index(artifact, path)
    artifact["serving_index"] = {**report, "sha256": file_digest(path)}
    return path


def index_core(path):
    """Model, source and cutoff of a cached index, without loading any player."""
    from contextlib import closing
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        metadata = {key: _decode(value) for key, value in
                    db.execute("SELECT key,value FROM metadata WHERE key IN ('schema','core')")}
    if metadata.get("schema") != INDEX_SCHEMA or not isinstance(metadata.get("core"), dict):
        raise ComparatorIndexError("cached serving index schema mismatch")
    return metadata["core"]


def verify_serving_index(artifact, path):
    descriptor = artifact.get("serving_index") or {}
    if not descriptor.get("sha256") or file_digest(path) != descriptor["sha256"]:
        raise ComparatorIndexError("cached serving index digest mismatch")
    from contextlib import closing
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        schema = db.execute("SELECT value FROM metadata WHERE key='schema'").fetchone()
        if not schema or _decode(schema[0]) != INDEX_SCHEMA:
            raise ComparatorIndexError("cached serving index schema mismatch")
        metadata = {key: _decode(value) for key, value in db.execute("SELECT key,value FROM metadata")}
        required = {"schema", "core", "market_core", "feature_state_schema", "feature_state_header"}
        source = artifact["feature_state"]
        header = {key: value for key, value in source.items() if key not in _FEATURE_STATE_TABLES}
        if (not required.issubset(metadata) or "feature_state_metadata" in metadata
                or metadata["feature_state_header"] != header
                or metadata["feature_state_schema"] != source["schema_version"]):
            raise ComparatorIndexError("cached serving index metadata mismatch")
        if db.execute("SELECT COUNT(*) FROM player_states").fetchone()[0] != len(artifact["players"]):
            raise ComparatorIndexError("cached serving index player count mismatch")
    return descriptor


def build_comparator_index(artifact: Mapping, target: Path) -> dict:
    """Write a replace-atomically indexed serving copy, without editing source."""
    target = Path(target)
    source = artifact.get("feature_state")
    if (
        int(artifact.get("schema") or 0) != 1
        or not isinstance(source, dict)
        or not isinstance(source.get("players"), dict)
        or not isinstance(artifact.get("players"), list)
        or not isinstance(artifact.get("model"), dict)
        or not artifact.get("generated_at")
    ):
        raise ComparatorIndexError("invalid comparator snapshot for indexing")

    allowed = {
        f'{str(row.get("tour") or "").lower()}:{str(row.get("player_id") or "")}'
        for row in artifact["players"] if isinstance(row, dict)
    }
    states = source["players"]
    if not allowed or not allowed.issubset(states):
        raise ComparatorIndexError("canonical directory and feature states disagree")

    core = {key: value for key, value in artifact.items() if key not in {"feature_state", "players", "market_state"}}
    core["schema"] = 1
    market_state = artifact.get("market_state") or {}
    market_players = market_state.get("players") or {}
    if not isinstance(market_players, dict):
        raise ComparatorIndexError("invalid market evidence")
    source_schema = source.get("schema_version")
    if source_schema is None:
        raise ComparatorIndexError("missing feature state schema")

    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(target.name + ".tmp")
    temp.unlink(missing_ok=True)
    conn = sqlite3.connect(temp)
    try:
        conn.execute("PRAGMA journal_mode=OFF")
        conn.execute("PRAGMA synchronous=OFF")
        conn.execute("CREATE TABLE metadata(key TEXT PRIMARY KEY, value BLOB NOT NULL)")
        conn.execute("CREATE TABLE player_states(player_key TEXT PRIMARY KEY, payload BLOB NOT NULL)")
        conn.execute("CREATE TABLE market_states(player_key TEXT PRIMARY KEY, payload BLOB NOT NULL)")
        conn.execute("CREATE TABLE h2h_buckets(bucket INTEGER PRIMARY KEY, payload BLOB NOT NULL)")
        conn.executemany("INSERT INTO metadata(key,value) VALUES (?,?)", [
            ("schema", _encode(INDEX_SCHEMA)),
            ("core", _encode(core)),
            ("feature_state_schema", _encode(int(source_schema))),
            ("feature_state_header", _encode({
                key: value for key, value in source.items() if key not in _FEATURE_STATE_TABLES
            })),
            ("market_core", _encode({key: value for key, value in market_state.items() if key != "players"})),
        ])
        conn.executemany(
            "INSERT INTO player_states(player_key,payload) VALUES (?,?)",
            ((key, _encode(states[key])) for key in sorted(allowed)),
        )
        conn.executemany(
            "INSERT INTO market_states(player_key,payload) VALUES (?,?)",
            ((key, _encode(market_players[key])) for key in sorted(allowed) if key in market_players),
        )
        total_h2h = 0
        buckets = [[] for _ in range(H2H_BUCKETS)]
        for surface_key, rows in (("", source.get("h2h") or []), ("surface", source.get("surface_h2h") or [])):
            for row in rows:
                left, right = str(row.get("left") or ""), str(row.get("right") or "")
                if left not in allowed or right not in allowed:
                    continue
                surface = str(row.get("surface") or "") if surface_key else ""
                buckets[_pair_bucket(left, right)].append([
                    left, right, surface,
                    int(row.get("wins_left") or 0), int(row.get("wins_right") or 0),
                ])
                total_h2h += 1
        conn.executemany(
            "INSERT INTO h2h_buckets(bucket,payload) VALUES (?,?)",
            ((i, _encode(rows)) for i, rows in enumerate(buckets) if rows),
        )
        del buckets
        conn.commit()
        verified = conn.execute("SELECT COUNT(*) FROM player_states").fetchone()[0]
        if verified != len(allowed):
            raise ComparatorIndexError("player state index row count mismatch")
        if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ComparatorIndexError("comparator SQLite integrity failure")
    except Exception:
        conn.close()
        temp.unlink(missing_ok=True)
        raise
    else:
        conn.close()
        temp.replace(target)
    return {"players": len(allowed), "h2h": total_h2h, "bytes": target.stat().st_size, "model_version": str(core["model"].get("model_version") or "")}


def _canonical_lookup(directory: Mapping, value: str, tour: str) -> dict:
    """Exact canonical ID or unambiguous exact name; never fuzzy link."""
    raw = str(value or "").strip()
    normalized = comparator_name_key(raw)
    matches = []
    for row in directory.get("players") or ():
        if not isinstance(row, dict) or str(row.get("tour") or "").lower() != tour:
            continue
        if str(row.get("player_id") or "") == raw and raw:
            return row
        if raw and normalized and normalized in (
            comparator_name_key(row.get("name")),
            *(comparator_name_key(alias) for alias in (row.get("aliases") or ())),
        ):
            matches.append(row)
    unique = {str(row.get("player_id") or ""): row for row in matches}
    unique.pop("", None)
    if len(unique) == 1:
        return next(iter(unique.values()))
    if len(unique) > 1:
        raise ComparatorIndexError("ambiguous_player")
    raise ComparatorIndexError("player_not_found")


def load_pair_artifact(path: Path, directory: Mapping, *, player1: str, player2: str, tour: str) -> dict:
    """Load just enough authentic canonical evidence for a two-player compare."""
    tour = str(tour or "").strip().lower()
    if tour not in {"atp", "wta"}:
        raise ComparatorIndexError("invalid_tour")
    left = _canonical_lookup(directory, player1, tour)
    right = _canonical_lookup(directory, player2, tour)
    key1 = f'{tour}:{left["player_id"]}'
    key2 = f'{tour}:{right["player_id"]}'
    if (key1 == key2 or
            comparator_name_key(left.get("name")) == comparator_name_key(right.get("name"))):
        raise ComparatorIndexError("same_player")
    uri = f"file:{Path(path).resolve()}?mode=ro&immutable=1"
    with sqlite3.connect(uri, uri=True, timeout=5) as conn:
        def metadata(key):
            row = conn.execute("SELECT value FROM metadata WHERE key=?", (key,)).fetchone()
            if row is None:
                raise ComparatorIndexError("index_metadata_missing")
            return _decode(row[0])
        if metadata("schema") != INDEX_SCHEMA:
            raise ComparatorIndexError("unsupported_index_schema")
        core = metadata("core")
        if (
            str(core.get("generated_at") or "") != str(directory.get("generated_at") or "")
            or str((core.get("model") or {}).get("model_version") or "") != str(directory.get("model_version") or "")
        ):
            raise ComparatorIndexError("comparator index / directory mismatch")
        states = {}
        for key in (key1, key2):
            row = conn.execute("SELECT payload FROM player_states WHERE player_key=?", (key,)).fetchone()
            if row is None:
                raise ComparatorIndexError("canonical_player_state_missing")
            states[key] = _decode(row[0])
        market_core = metadata("market_core")
        markets = {}
        for key in (key1, key2):
            row = conn.execute("SELECT payload FROM market_states WHERE player_key=?", (key,)).fetchone()
            if row:
                markets[key] = _decode(row[0])
        bucket = conn.execute(
            "SELECT payload FROM h2h_buckets WHERE bucket=?",
            (_pair_bucket(key1, key2),),
        ).fetchone()
        candidates = _decode(bucket[0]) if bucket else []
        records = [
            (l, r, surface, wl, wr)
            for l, r, surface, wl, wr in candidates
            if (l == key1 and r == key2) or (l == key2 and r == key1)
        ]
        header = metadata("feature_state_header")
        if not isinstance(header, dict):
            raise ComparatorIndexError("index_metadata_missing")
        h2h, surface_h2h = [], []
        for l, r, surf, wins_l, wins_r in records:
            record = {"left": l, "right": r, "wins_left": wins_l, "wins_right": wins_r}
            if surf:
                surface_h2h.append({**record, "surface": surf})
            else:
                h2h.append(record)
        return {
            **core,
            "players": [left, right],
            "market_state": {**market_core, "players": markets} if market_core else None,
            "feature_state": {
                **header,
                "schema_version": metadata("feature_state_schema"),
                "players": states,
                "h2h": h2h,
                "surface_h2h": surface_h2h,
            },
        }
