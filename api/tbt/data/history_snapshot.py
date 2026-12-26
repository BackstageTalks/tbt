from __future__ import annotations

import hashlib
import json
import re
from sys import intern
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import pandas as pd

from tbt.schemas import MatchRecord
from tbt.utils import deterministic_id, is_rate_stat_field
from .provider_context import merge_provider_context, minimize_provider_payload
from .offline_odds import norm_text

SNAPSHOT_SCHEMA_VERSION = 2
MANIFEST_SCHEMA_VERSION = 1
PARTITION_PATTERN = re.compile(r"^history-(\d{4})\.parquet$")


def _json_dumps(value: Any) -> str:
    return json.dumps(
        value if value is not None else {},
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )


def _json_loads(
    value: Any,
    *,
    field: str = "json",
    strict: bool = False,
    decoder=None,
) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if value is None:
        return {}
    try:
        if pd.isna(value):
            return {}
    except (TypeError, ValueError):
        pass
    if value == "":
        return {}

    try:
        loaded = decoder(str(value)) if decoder else json.loads(str(value))
    except (TypeError, ValueError, json.JSONDecodeError) as exc:
        if strict:
            raise ValueError(f"Malformed {field}") from exc
        return {}

    if not isinstance(loaded, dict):
        if strict:
            raise ValueError(f"Invalid {field}: expected JSON object")
        return {}
    return loaded


def _validate_stats(stats: dict[str, Any]) -> dict[str, Any]:
    """Validate stored canonical statistics without imputing missing values."""
    import math
    from numbers import Real

    validated: dict[str, Any] = {}
    for key, value in stats.items():
        if value in (None, ""):
            validated[intern(key)] = None
            continue
        if isinstance(value, bool) or not isinstance(value, Real):
            raise ValueError(f"Invalid statistic value for {key}: {value!r}")
        numeric = float(value)
        if not math.isfinite(numeric):
            raise ValueError(f"Non-finite statistic value for {key}: {value!r}")
        if is_rate_stat_field(key) and not 0.0 <= numeric <= 1.0:
            raise ValueError(f"Rate statistic out of range for {key}: {value!r}")
        validated[intern(key)] = numeric
    return validated


# A pinned 2023 Wimbledon pilot imported five count-valued source cells using
# a key otherwise reserved for a fractional break-point win rate.  Keep the CDB
# bytes untouched, but expose these proven counts under an explicit count key
# instead of allowing a raw 4 to become a model input rate.  This narrow
# compatibility rule can be retired after a separately audited CDB migration.
_WIMBLEDON_2023_COUNT_PAIRS = frozenset({
    frozenset(("ons jabeur", "elena rybakina")),
    frozenset(("madison keys", "aryna sabalenka")),
    frozenset(("ons jabeur", "aryna sabalenka")),
    frozenset(("elina svitolina", "marketa vondrousova")),
    frozenset(("marketa vondrousova", "ons jabeur")),
})


def _interpret_wimbledon_2023_count_fields(
    stats: dict[str, Any], *, tour: str, scheduled_at: datetime,
    tournament: str, player1_name: str, player2_name: str,
) -> dict[str, Any]:
    """Preserve pinned pilot counts without treating them as probability rates."""
    from numbers import Real
    import math

    if (
        tour.lower() != "wta"
        or scheduled_at.year != 2023
        or "wimbledon" not in norm_text(tournament)
        or frozenset((norm_text(player1_name), norm_text(player2_name)))
        not in _WIMBLEDON_2023_COUNT_PAIRS
    ):
        return stats

    translated = dict(stats)
    for side in ("p1", "p2"):
        rate_key = f"{side}_break_points_won"
        if rate_key not in translated or translated[rate_key] is None:
            continue
        # After a canonical rewrite, NULL-only fills can add a genuine
        # rate alongside the migrated count. Validate the count here and
        # leave the rate for the normal [0, 1] checks in both readers.
        count_key = f"{rate_key}_count"
        count = translated.get(count_key, translated[rate_key])
        if (
            isinstance(count, bool)
            or not isinstance(count, Real)
            or not math.isfinite(float(count))
            or not float(count).is_integer()
            or not 0 <= count <= 200
        ):
            raise ValueError(f"Invalid pinned Wimbledon count for {rate_key}: {count!r}")
        if count_key not in translated:
            translated[count_key] = translated.pop(rate_key)
    return translated


def _dt(value: Any) -> datetime:
    value = _none_if_na(value)
    if value in (None, ""):
        raise ValueError("Missing historical scheduled_at")
    try:
        if isinstance(value, datetime):
            result = value
        else:
            result = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Invalid historical scheduled_at: {value!r}") from exc
    if result.tzinfo is None:
        result = result.replace(tzinfo=timezone.utc)
    return result.astimezone(timezone.utc)


def _none_if_na(value: Any) -> Any:
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return value


def _text_or_empty(value: Any) -> str:
    value = _none_if_na(value)
    if value in (None, ""):
        return ""
    text = str(value).strip()
    if text.lower() in {"nan", "none", "null", "<na>", "nat"}:
        return ""
    return text


def _record_to_row(match: MatchRecord) -> dict[str, Any]:
    return {
        "match_id": str(match.match_id),
        "tour": str(match.tour or "").lower(),
        "scheduled_at": match.scheduled_at.astimezone(timezone.utc),
        "player1_id": str(match.player1_id or ""),
        "player1_name": str(match.player1_name or ""),
        "player2_id": str(match.player2_id or ""),
        "player2_name": str(match.player2_name or ""),
        "surface": str(match.surface or "unknown"),
        "tournament": str(match.tournament or ""),
        "tournament_id": str(match.tournament_id or ""),
        "tournament_level": str(match.tournament_level or ""),
        "round_name": str(match.round_name or ""),
        "player1_rank": match.player1_rank,
        "player2_rank": match.player2_rank,
        "winner_id": str(match.winner_id) if match.winner_id else None,
        "status": str(match.status or ""),
        "best_of": match.best_of,
        "indoor": match.indoor,
        "stats_json": _json_dumps(match.stats if isinstance(match.stats, dict) else {}),
        "provider_context_json": _json_dumps(minimize_provider_payload(match.provider_payload)),
    }


def write_snapshot(matches: Iterable[MatchRecord], path: str | Path) -> dict[str, Any]:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    ordered = sorted(list(matches), key=lambda item: (item.scheduled_at, str(item.match_id)))
    frame = pd.DataFrame([_record_to_row(match) for match in ordered])
    if frame.empty:
        raise ValueError("Refusing to write an empty training snapshot")
    temporary = path.with_name(path.name + ".tmp")
    try:
        frame.to_parquet(
            temporary,
            engine="pyarrow",
            compression="zstd",
            index=False,
        )
        digest = hashlib.sha256(temporary.read_bytes()).hexdigest()
        temporary.replace(path)
    finally:
        if temporary.exists():
            temporary.unlink()
    timestamps = pd.to_datetime(frame["scheduled_at"], utc=True)
    return {
        "snapshot_schema_version": SNAPSHOT_SCHEMA_VERSION,
        "rows": int(len(frame)),
        "history_start": timestamps.min().isoformat(),
        "history_end": timestamps.max().isoformat(),
        "sha256": digest,
        "bytes": int(path.stat().st_size),
        "raw_provider_payload_included": False,
        "provider_context": (
            "identity + canonical category + compact venue/location + "
            "_tbt_environment only"
        ),
    }


def load_snapshot(path: str | Path, before: datetime | None = None, *, compact=False) -> list[MatchRecord]:
    path = Path(path)
    if not path.is_file() or path.stat().st_size == 0:
        raise FileNotFoundError(f"History snapshot missing or empty: {path}")
    frame = pd.read_parquet(path, engine="pyarrow")
    if "scheduled_at" not in frame.columns:
        raise ValueError("Invalid history snapshot: scheduled_at column is missing")
    if before is not None:
        cutoff = pd.Timestamp(before.astimezone(timezone.utc))
        scheduled = pd.to_datetime(frame["scheduled_at"], utc=True)
        frame = frame.loc[scheduled < cutoff]

    matches: list[MatchRecord] = []
    # Preserve whole-column pandas dtypes while bounding temporary row dictionaries.
    # MatchRecord dictionaries stay independent. Only immutable strings are shared.
    strings = {}
    def shared(text):
        return strings.setdefault(text, text)

    text_field = _text_or_empty
    decoder = None
    if compact:
        def text_field(value):
            return shared(_text_or_empty(value))

        decoder = json.JSONDecoder(object_hook=lambda obj: {shared(k): v for k, v in obj.items()}).decode
    columns = list(frame.columns)
    for row_number, values in enumerate(frame.itertuples(index=False, name=None), start=1):
        row = dict(zip(columns, values))
        scheduled_at = _dt(row.get("scheduled_at"))
        match_id = _text_or_empty(row.get("match_id"))
        player1_id = text_field(row.get("player1_id"))
        player2_id = text_field(row.get("player2_id"))

        if not match_id:
            raise ValueError(
                f"Invalid history snapshot row {row_number}: missing match identity"
            )
        if not player1_id or not player2_id:
            raise ValueError(
                f"Invalid history snapshot row {row_number}: missing player identity"
            )
        if player1_id == player2_id:
            raise ValueError(
                f"Invalid history snapshot row {row_number}: identical player identities"
            )

        matches.append(
            MatchRecord(
                match_id=match_id,
                tour=text_field(row.get("tour")).lower(),
                scheduled_at=scheduled_at,
                player1_id=player1_id,
                player1_name=text_field(row.get("player1_name")),
                player2_id=player2_id,
                player2_name=text_field(row.get("player2_name")),
                surface=text_field(row.get("surface")) or "unknown",
                tournament=text_field(row.get("tournament")),
                tournament_id=text_field(row.get("tournament_id")),
                tournament_level=text_field(row.get("tournament_level")),
                round_name=text_field(row.get("round_name")),
                player1_rank=_none_if_na(row.get("player1_rank")),
                player2_rank=_none_if_na(row.get("player2_rank")),
                winner_id=text_field(row.get("winner_id")) or None,
                status=text_field(row.get("status")),
                best_of=_none_if_na(row.get("best_of")),
                indoor=_none_if_na(row.get("indoor")),
                stats=_validate_stats(
                    _interpret_wimbledon_2023_count_fields(
                        _json_loads(
                            row.get("stats_json"),
                            field="stats_json",
                            strict=True,
                        ),
                        tour=text_field(row.get("tour")),
                        scheduled_at=scheduled_at,
                        tournament=text_field(row.get("tournament")),
                        player1_name=text_field(row.get("player1_name")),
                        player2_name=text_field(row.get("player2_name")),
                    )
                ),
                provider_payload=_json_loads(row.get("provider_context_json"), decoder=decoder),
            )
        )
    matches.sort(key=lambda item: (item.scheduled_at, str(item.match_id)))
    return matches


def partition_path(directory: str | Path, year: int) -> Path:
    return Path(directory) / f"history-{int(year):04d}.parquet"


def manifest_path(directory: str | Path) -> Path:
    return Path(directory) / "history_manifest.json"


def list_partition_years(directory: str | Path) -> list[int]:
    directory = Path(directory)
    years: list[int] = []
    if not directory.is_dir():
        return years
    for path in directory.iterdir():
        match = PARTITION_PATTERN.match(path.name)
        if match and path.is_file() and path.stat().st_size > 0:
            years.append(int(match.group(1)))
    return sorted(set(years))


def load_manifest(directory: str | Path) -> dict[str, Any]:
    path = manifest_path(directory)
    if not path.is_file():
        return {}
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, ValueError, json.JSONDecodeError):
        return {}


def write_manifest(directory: str | Path, manifest: dict[str, Any]) -> Path:
    path = manifest_path(directory)
    path.parent.mkdir(parents=True, exist_ok=True)
    manifest = dict(manifest)
    manifest["manifest_schema_version"] = MANIFEST_SCHEMA_VERSION
    manifest["partition_schema_version"] = SNAPSHOT_SCHEMA_VERSION
    manifest["generated_at"] = datetime.now(timezone.utc).isoformat()
    manifest.setdefault("storage_policy", {"identity_provider": "firebase", "year_independent": True})
    temporary = path.with_suffix(path.suffix + ".tmp")
    temporary.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    temporary.replace(path)
    return path


def update_year_manifest(
    directory: str | Path,
    year: int,
    partition_meta: dict[str, Any],
    *,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    manifest = load_manifest(directory)
    years = manifest.setdefault("years", {})
    previous = years.get(str(year), {}) if isinstance(years, dict) else {}
    entry = dict(previous) if isinstance(previous, dict) else {}
    entry.update(partition_meta)
    entry["year"] = int(year)
    entry["asset"] = partition_path(directory, year).name
    entry.setdefault(
        "coverage_status",
        "partitioned_history",
    )
    if extra:
        entry.update(extra)
    years[str(year)] = entry
    manifest["years"] = years
    write_manifest(directory, manifest)
    return manifest


def write_year_partition(
    matches: Iterable[MatchRecord],
    directory: str | Path,
    year: int,
    *,
    extra_manifest: dict[str, Any] | None = None,
) -> dict[str, Any]:
    year = int(year)
    selected = [
        match
        for match in matches
        if match.scheduled_at.astimezone(timezone.utc).year == year
    ]
    if not selected:
        raise ValueError(f"Refusing to write empty history partition for {year}")
    path = partition_path(directory, year)
    meta = write_snapshot(selected, path)
    update_year_manifest(directory, year, meta, extra=extra_manifest)
    return meta


def sync_year_partition(
    matches: Iterable[MatchRecord],
    directory: str | Path,
    year: int,
    *,
    extra_manifest: dict[str, Any] | None = None,
) -> tuple[Path | None, bool]:
    """Persist exactly one UTC-year partition, removing it when now empty.

    Returns ``(path, removed)``.  ``path`` is the written partition when the
    year still contains rows.  ``removed`` is true only when an existing local
    partition or manifest entry had to be removed.  This is used when a provider
    correction moves the last match across a UTC year boundary.
    """
    year = int(year)
    selected = [
        match
        for match in matches
        if match.scheduled_at.astimezone(timezone.utc).year == year
    ]
    if selected:
        write_year_partition(
            selected,
            directory,
            year,
            extra_manifest=extra_manifest,
        )
        return partition_path(directory, year), False

    path = partition_path(directory, year)
    manifest = load_manifest(directory)
    years = manifest.get("years") if isinstance(manifest, dict) else None
    had_manifest_entry = isinstance(years, dict) and str(year) in years
    had_file = path.is_file()

    if had_file:
        path.unlink()
    if had_manifest_entry:
        years.pop(str(year), None)
        manifest["years"] = years
        write_manifest(directory, manifest)

    return None, bool(had_file or had_manifest_entry)


def _release_partition_memory() -> None:
    """Best effort: return unused native allocator buffers, never live records."""
    import sys

    try:
        import pyarrow as pa
        pa.default_memory_pool().release_unused()
    except (ImportError, AttributeError, OSError, RuntimeError, NotImplementedError):
        pass

    if sys.platform == "linux":
        try:
            import ctypes
            # Available with glibc; musl/other allocators need not export it.
            trim = ctypes.CDLL(None).malloc_trim
            trim.argtypes = [ctypes.c_size_t]
            trim.restype = ctypes.c_int
            trim(0)
        except (ImportError, AttributeError, OSError, RuntimeError, NotImplementedError):
            pass


def load_partitions(
    directory: str | Path,
    *,
    years: Iterable[int] | None = None,
    before: datetime | None = None,
    compact: bool = False,
    release_unused_memory: bool = False,
) -> list[MatchRecord]:
    directory = Path(directory)
    manifest_file = manifest_path(directory)
    if not manifest_file.is_file():
        raise FileNotFoundError(
            f"Required history manifest is missing: {manifest_file.name}"
        )

    manifest = load_manifest(directory)
    manifest_years = manifest.get("years") if isinstance(manifest, dict) else None
    if not isinstance(manifest_years, dict) or not manifest_years:
        raise ValueError("Invalid history manifest: missing years map")

    expected_years = set()
    try:
        for year_key, metadata in manifest_years.items():
            year = int(year_key)
            if not isinstance(metadata, dict):
                raise ValueError(f"Invalid history manifest entry for year {year}")
            asset = str(metadata.get("asset") or f"history-{year:04d}.parquet")
            expected_asset = partition_path(directory, year).name
            if asset != expected_asset:
                raise ValueError(
                    f"Invalid history manifest asset for {year}: {asset}"
                )
            expected_years.add(year)
    except (TypeError, ValueError) as exc:
        if isinstance(exc, ValueError) and str(exc).startswith("Invalid history manifest"):
            raise
        raise ValueError("Invalid history manifest year key") from exc

    # Validate the complete manifest inventory before honoring a narrower caller
    # selection. A partially downloaded corpus must never look valid merely
    # because the caller happened to request a surviving year.
    for year in sorted(expected_years):
        path = partition_path(directory, year)
        if not path.is_file() or path.stat().st_size <= 0:
            raise FileNotFoundError(
                f"History manifest requires missing partition: {path.name}"
            )

    if years is not None:
        selected_years = sorted(set(int(year) for year in years))
        missing_from_manifest = sorted(set(selected_years) - expected_years)
        if missing_from_manifest:
            raise FileNotFoundError(
                "History manifest does not contain requested partition(s): "
                + ", ".join(f"history-{year:04d}.parquet" for year in missing_from_manifest)
            )
    else:
        selected_years = sorted(expected_years)

    matches: list[MatchRecord] = []
    for year in selected_years:
        matches.extend(load_snapshot(partition_path(directory, year), before=before, compact=compact))
        if release_unused_memory:
            _release_partition_memory()

    matches.sort(key=lambda item: (item.scheduled_at, str(item.match_id)))
    return matches


def _legacy_meta(legacy_snapshot: str | Path) -> dict[str, Any]:
    legacy_path = Path(legacy_snapshot)
    candidates = [
        legacy_path.with_name(f"{legacy_path.stem}.meta.json"),
        legacy_path.with_name("training_snapshot.meta.json"),
    ]
    for candidate in candidates:
        if not candidate.is_file():
            continue
        try:
            value = json.loads(candidate.read_text(encoding="utf-8"))
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        if isinstance(value, dict):
            return value
    return {}


def migrate_legacy_snapshot(
    legacy_snapshot: str | Path,
    directory: str | Path,
) -> dict[str, Any]:
    """Split the old monolithic snapshot locally without reading Supabase.

    V20.6 also carries the old ``source_updated_at_max`` cursor forward.  Without
    this, the first hot-tier sync after partitioning could unnecessarily re-read more of the
    operational buffer than required.
    """
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)

    legacy_path = Path(legacy_snapshot)
    matches = load_snapshot(legacy_path)
    legacy_meta = _legacy_meta(legacy_path)

    by_year: dict[int, list[MatchRecord]] = {}
    for match in matches:
        year = match.scheduled_at.astimezone(timezone.utc).year
        by_year.setdefault(year, []).append(match)

    for year, year_matches in sorted(by_year.items()):
        path = partition_path(directory, year)
        existing = load_snapshot(path) if path.is_file() and path.stat().st_size > 0 else []
        merged = merge_matches(existing, year_matches)
        write_year_partition(
            merged,
            directory,
            year,
            extra_manifest={
                "migration_source": legacy_path.name,
                "coverage_status": (
                    "legacy_snapshot_seed"
                ),
            },
        )

    manifest = load_manifest(directory)
    source_updated_at_max = legacy_meta.get("source_updated_at_max")
    if source_updated_at_max:
        manifest["source_updated_at_max"] = source_updated_at_max
    manifest["migration"] = {
        "source": legacy_path.name,
        "legacy_rows": len(matches),
        "legacy_sha256": legacy_meta.get("sha256"),
        "source_updated_at_max": source_updated_at_max,
        "migrated_at": datetime.now(timezone.utc).isoformat(),
        "supabase_used": False,
    }
    write_manifest(directory, manifest)
    return manifest


def ensure_partitions(
    directory: str | Path,
    *,
    legacy_snapshot: str | Path | None = None,
) -> dict[str, Any]:
    if list_partition_years(directory):
        manifest = load_manifest(directory)
        if not manifest:
            manifest = {"years": {}}
            for year in list_partition_years(directory):
                matches = load_snapshot(partition_path(directory, year))
                meta = write_snapshot(matches, partition_path(directory, year))
                update_year_manifest(directory, year, meta)
            manifest = load_manifest(directory)
        return manifest
    if legacy_snapshot is not None and Path(legacy_snapshot).is_file():
        return migrate_legacy_snapshot(legacy_snapshot, directory)
    raise FileNotFoundError(
        "No partitioned history is available and no legacy training_snapshot.parquet was supplied"
    )


__all__ = [
    "MANIFEST_SCHEMA_VERSION",
    "SNAPSHOT_SCHEMA_VERSION",
    "ensure_partitions",
    "list_partition_years",
    "load_manifest",
    "load_partitions",
    "load_snapshot",
    "merge_matches",
    "manifest_path",
    "merge_provider_context",
    "migrate_legacy_snapshot",
    "minimize_provider_payload",
    "partition_path",
    "update_year_manifest",
    "write_manifest",
    "write_snapshot",
    "write_year_partition",
    "sync_year_partition",
]

# ---------------------------------------------------------------------------
# Canonical merge helpers shared by direct provider bootstrap and hot-tier sync
# ---------------------------------------------------------------------------

def _canonical_match_id(match: MatchRecord) -> str:
    payload = match.provider_payload if isinstance(match.provider_payload, dict) else {}
    value = payload.get("_tbt_canonical_match_id")
    return str(value) if value not in (None, "") else str(match.match_id or "")


def _provider_event_id(match: MatchRecord) -> str | None:
    payload = match.provider_payload if isinstance(match.provider_payload, dict) else {}
    for key in (
        "_tbt_provider_event_id",
        "provider_event_id",
        "event_id",
        "eventId",
        "id",
    ):
        value = payload.get(key)
        if value not in (None, ""):
            return str(value)
    event = payload.get("event") if isinstance(payload.get("event"), dict) else {}
    value = event.get("id")
    return str(value) if value not in (None, "") else None


def _signature(match: MatchRecord) -> tuple[str, str, tuple[str, str], str]:
    return (
        str(match.tour or "").lower(),
        match.scheduled_at.astimezone(timezone.utc).date().isoformat(),
        tuple(sorted((str(match.player1_id or ""), str(match.player2_id or "")))),
        str(match.round_name or "").strip().lower(),
    )


def _richness(match: MatchRecord) -> tuple[int, int, int, int]:
    payload = match.provider_payload if isinstance(match.provider_payload, dict) else {}
    env = payload.get("_tbt_environment")
    environment_score = 2 if isinstance(env, dict) and env.get("venue_resolved") else int(bool(env))
    stats = match.stats if isinstance(match.stats, dict) else {}
    stats_score = sum(value not in (None, "") for value in stats.values())
    normalized = sum(
        value not in (None, "", "unknown")
        for value in (
            match.tournament,
            match.tournament_id,
            match.tournament_level,
            match.round_name,
            match.surface,
            match.status,
            match.best_of,
            match.indoor,
            match.player1_rank,
            match.player2_rank,
        )
    )
    return (environment_score, stats_score, normalized, len(minimize_provider_payload(payload)))


def _merge_record(existing: MatchRecord, incoming: MatchRecord) -> MatchRecord:
    from copy import deepcopy
    from dataclasses import replace

    if not _compatible_players(existing, incoming):
        raise ValueError("Cannot merge incompatible player/tour identities")
    if (_provider_event_id(existing) and _provider_event_id(incoming)
            and _provider_event_id(existing) != _provider_event_id(incoming)):
        raise ValueError("Cannot merge conflicting provider event identities")
    prefer_incoming = _richness(incoming) >= _richness(existing)
    if existing.player1_id != incoming.player1_id:
        if prefer_incoming:
            existing = existing.swapped()
        else:
            incoming = incoming.swapped()
    base = deepcopy(incoming if prefer_incoming else existing)
    other = existing if prefer_incoming else incoming

    merged_stats = dict(existing.stats or {})
    for key, value in (incoming.stats or {}).items():
        if value not in (None, ""):
            merged_stats[key] = value

    updates: dict[str, Any] = {
        "provider_payload": merge_provider_context(
            existing.provider_payload,
            incoming.provider_payload,
        ),
        "stats": merged_stats,
        # merge_matches(existing, incoming) is precedence ordered: the incoming
        # record is the newer provider observation. Schedule is mutable provider
        # state and must not be selected by data richness, otherwise an enriched
        # old row can hide a corrected actual start time.
        "scheduled_at": incoming.scheduled_at,
    }
    for field_name in (
        "tournament",
        "tournament_id",
        "tournament_level",
        "round_name",
        "surface",
        "status",
        "player1_rank",
        "player2_rank",
        "best_of",
        "indoor",
    ):
        current = getattr(base, field_name)
        candidate = getattr(other, field_name)
        if current in (None, "", "unknown") and candidate not in (None, "", "unknown"):
            updates[field_name] = candidate
    # Result precedence follows provider observation order, not data richness.
    # A newer completed observation may legitimately correct a previously
    # published winner while an older row still carries richer statistics.
    if incoming.is_completed:
        updates["winner_id"] = incoming.winner_id
    elif not base.winner_id and other.winner_id:
        updates["winner_id"] = other.winner_id
    # A rank filled from the other record must not inherit the base's claim.
    claims = []
    for name in ("player1_rank", "player2_rank"):
        source = other if name in updates else base
        if getattr(source, name) is not None:
            claims.append((source.provider_payload or {}).get("_tbt_rank_provenance"))
    context = updates["provider_payload"]
    context.pop("_tbt_rank_provenance", None)
    if claims and isinstance(claims[0], dict) and all(c == claims[0] for c in claims):
        context["_tbt_rank_provenance"] = deepcopy(claims[0])
    return replace(base, **updates)


def _compatible_players(left, right):
    return (str(left.tour).lower() == str(right.tour).lower()
            and bool(left.player1_id) and bool(left.player2_id)
            and left.player1_id != left.player2_id
            and {left.player1_id, left.player2_id} == {right.player1_id, right.player2_id})


def _fallback_identity_agrees(left, right):
    # Synthetic match IDs intentionally omit tournament/time detail, so they are
    # never sufficient on their own. Missing provider IDs require exact time
    # plus positive tournament agreement.
    if left.scheduled_at != right.scheduled_at or _signature(left) != _signature(right):
        return False
    if left.tournament_id and right.tournament_id:
        return str(left.tournament_id) == str(right.tournament_id)
    left_name = str(left.tournament or "").strip().casefold()
    right_name = str(right.tournament or "").strip().casefold()
    return bool(left_name and left_name != "unknown" and left_name == right_name)


def _merge_identity(left, right, *, fallback=False):
    if not _compatible_players(left, right):
        return False
    a, b = _provider_event_id(left), _provider_event_id(right)
    if a and b:
        return a == b
    if fallback:
        return _fallback_identity_agrees(left, right)
    if _canonical_match_id(left) and _canonical_match_id(left) == _canonical_match_id(right):
        return _fallback_identity_agrees(left, right)
    return False


def _collision_tournament_token(match: MatchRecord) -> str:
    return " ".join(str(match.tournament or "").strip().casefold().split())


def _disambiguate_proven_distinct_collisions(records: list[MatchRecord]) -> list[MatchRecord]:
    """Give stable IDs only to collisions that are positively distinct.

    The provider's canonical match id intentionally survives schedule/provider-id
    corrections.  Therefore a synthetic-id collision is split only when every
    record has a unique provider event id, tournament label and exact timestamp.
    Ambiguous collisions fail closed instead of being silently merged or counted
    twice.
    """
    from dataclasses import replace

    by_canonical: dict[str, int | list[int]] = {}
    for index, match in enumerate(records):
        _append_index(by_canonical, _canonical_match_id(match), index)

    resolved = list(records)
    for canonical, indices in by_canonical.items():
        if isinstance(indices, int):
            continue

        providers = [_provider_event_id(records[index]) for index in indices]
        tournaments = [_collision_tournament_token(records[index]) for index in indices]
        timestamps = [
            records[index].scheduled_at.astimezone(timezone.utc).isoformat()
            for index in indices
        ]

        proven_distinct = (
            canonical
            and all(providers)
            and len(set(providers)) == len(indices)
            and all(tournaments)
            and len(set(tournaments)) == len(indices)
            and len(set(timestamps)) == len(indices)
        )
        if not proven_distinct:
            # Preserve both records, but deliberately restore the shared canonical
            # ID so storage writers can fail closed instead of silently counting
            # an unresolved collision as two independent matches.
            for index in indices:
                match = records[index]
                context = merge_provider_context(
                    match.provider_payload,
                    {"_tbt_canonical_match_id": canonical},
                )
                resolved[index] = replace(
                    match,
                    match_id=canonical,
                    provider_payload=context,
                )
            continue

        for index, tournament_token in zip(indices, tournaments):
            match = records[index]
            context = merge_provider_context(
                match.provider_payload,
                {"_tbt_canonical_match_id": canonical},
            )
            resolved[index] = replace(
                match,
                match_id=deterministic_id(
                    ["canonical-collision-v1", canonical, tournament_token]
                ),
                provider_payload=context,
            )

    return resolved


def _index_rows(index, key):
    value = index.get(key)
    return () if value is None else ((value,) if isinstance(value, int) else value)


def _append_index(index, key, row):
    # Most historical identities are unique. Preserve repetitions and order
    # without allocating a list until the key is actually repeated.
    value = index.get(key)
    if value is None:
        index[key] = row
    elif isinstance(value, int):
        index[key] = [value, row]
    else:
        value.append(row)


def merge_matches(*groups: Iterable[MatchRecord]) -> list[MatchRecord]:
    records = []
    by_match, by_provider = {}, {}
    for group in groups:
        for match in group:
            provider = _provider_event_id(match)
            canonical = _canonical_match_id(match)
            indices = set(_index_rows(by_match, canonical))
            if provider:
                indices.update(_index_rows(by_provider, provider))
            candidates = [i for i in indices if _merge_identity(records[i], match)]
            if len(candidates) == 1:
                index = candidates[0]
                records[index] = _merge_record(records[index], match)
            else:
                index = len(records)
                records.append(match)
            _append_index(by_match, canonical, index)
            if provider:
                _append_index(by_provider, provider, index)

    del by_match, by_provider
    # A fallback signature contains the UTC date. Equal signatures cannot
    # cross UTC years; retain original order inside each year and bucket.
    by_year = {}
    for i, match in enumerate(records):
        by_year.setdefault(match.scheduled_at.astimezone(timezone.utc).year, []).append(i)
    neighbors = {}
    for year_indices in by_year.values():
        buckets = {}
        for i in year_indices:
            buckets.setdefault(_signature(records[i]), []).append(i)
        for indices in buckets.values():
            for offset, i in enumerate(indices):
                for j in indices[offset + 1:]:
                    if _merge_identity(records[i], records[j], fallback=True):
                        neighbors.setdefault(i, []).append(j)
                        neighbors.setdefault(j, []).append(i)
        del buckets
    # Only mutually unambiguous pairs qualify. A missing-ID record between two
    # conflicting provider events must not be assigned by input order.
    del by_year
    consumed, result = set(), []
    for i, match in enumerate(records):
        if i in consumed:
            continue
        choices = neighbors.get(i, ())
        if len(choices) == 1 and neighbors[choices[0]] == [i]:
            j = choices[0]
            match = _merge_record(match, records[j])
            consumed.add(j)
        result.append(match)
    result = _disambiguate_proven_distinct_collisions(result)
    return sorted(result, key=lambda item: (item.scheduled_at, str(item.match_id)))
