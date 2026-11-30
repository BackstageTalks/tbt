"""Aggregate-only audit of bracket context in the verified canonical feed.

Remote access is limited to ``gh release view/download``. No ReleaseStore is
constructed (its missing-release fallback can write), provider client is opened,
model is loaded, or Azure/CDB operation is performed. Raw rows and identifiers
never enter the output, including error messages.
"""
from __future__ import annotations

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))

from tbt.match_format import explicit_best_of_from_event, infer_best_of
from tbt.services.bracket import _comparison_context, native_id
from tbt.utils import normalize_surface

REPOSITORY = "BackstageTalks/tbt-data"
TAG = "tbt-predictions-v1"
MANIFEST = "_tbt_bundle_manifest.json"
FEED = "feed.json"
DEFAULT_CACHE = Path("/tmp/blinq-comparator-readonly-audit")
FORMAT_SOURCES = {
    "provider", "provider_payload", "provider_detail", "unknown",
    "inferred_atp_standard", "inferred_wta_standard", "inferred_itf_standard",
    "inferred_challenger_standard", "inferred_atp_grand_slam_main",
    "unsupported_format", "structured_finished_score", "structured_score_minimum",
}
PROVIDER_SOURCES = {"provider", "provider_payload", "provider_detail"}
SURFACES = {"hard", "clay", "grass", "indoor_hard"}
FIXTURE_KEYS = frozenset((
    "fixture", "id", "event_id", "match_id", "custom_id", "scheduled_at", "start_time",
    "tour", "surface", "indoor", "round", "round_name", "tournament", "competition",
    "tournament_level", "tournament_id", "tournament_logo_id", "edition_id", "season_id",
    "bestOf", "best_of", "setsToPlay", "sets_to_play", "best_of_source",
    "player1", "player2", "player1_id", "player2_id", "provider_payload", "provider_context",
    "_tbt_match_format", "homeTeam", "awayTeam", "season", "groundType", "status",
    "quality", "model_version", "generated_at", "event",
))
ROOT_KEYS = frozenset(("date", "generated_at", "upcoming", "prime_picks", "top_daily_picks",
                       "daily_picks", "value_picks", "doubles_picks", "ace_picks", "sg_picks"))
# Only category enums are printed, never unconstrained text from a private row.
CATEGORY_LABELS = {
    "atp", "wta", "atp challenger", "challenger men", "wta 125", "wta challenger",
    "itf", "itf men", "itf women", "itf men singles", "itf women singles",
    "challenger", "grand slam", "atp 250", "atp 500", "atp 1000",
    "wta 250", "wta 500", "wta 1000", "davis cup", "billie jean king cup", "unknown",
}


def _map(value):
    return value if isinstance(value, dict) else {}


def _label(value, allowed):
    if value is None or value == "":
        return "missing"
    if not isinstance(value, str):
        return "malformed"
    label = " ".join(value.strip().casefold().split())
    return label if label in allowed else "other"


def _format(value):
    return str(value) if type(value) is int and value in (3, 5) else "missing_or_invalid"


def _instant(value):
    if not isinstance(value, str):
        return None
    try:
        stamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return stamp if stamp.tzinfo is not None else None


def _raw_event(row, fixture):
    for owner in (fixture, row):
        for field in ("provider_payload", "provider_context"):
            payload = owner.get(field)
            if isinstance(payload, dict):
                return _map(payload.get("event")) or payload
        if isinstance(owner.get("tournament"), dict) and ("homeTeam" in owner or "awayTeam" in owner):
            return owner
    return None


def aggregate_context(feed, *, now=None):
    """Return only fixed-key aggregate counts; never retain a row or its IDs."""
    now = now or datetime.now(timezone.utc)
    if not isinstance(feed, dict):
        return {"status": "malformed_feed", "upcoming_count": 0}
    rows = feed.get("upcoming")
    if not isinstance(rows, list):
        return {"status": "missing_upcoming" if rows is None else "malformed_upcoming", "upcoming_count": 0}
    counts, fields, shapes = Counter(), Counter(), Counter()
    strict, normalized, identities, markers = Counter(), Counter(), Counter(), Counter()
    categories, tours, surfaces, formats, sources = (Counter() for _ in range(5))
    for row in rows:
        if not isinstance(row, dict):
            counts["malformed_rows"] += 1
            continue
        counts["object_rows"] += 1
        nested = row.get("fixture")
        if "fixture" in row and not isinstance(nested, dict):
            counts["malformed_fixture"] += 1
        fixture = nested if isinstance(nested, dict) else row
        counts["wrapped_fixture" if isinstance(nested, dict) else "flat_fixture"] += 1
        known = tuple(sorted(set(fixture) & FIXTURE_KEYS))
        shapes[known] += 1
        fields.update(known)
        counts["rows_with_other_keys"] += bool(set(fixture) - FIXTURE_KEYS)
        event_id = native_id(row.get("event_id") or fixture.get("event_id") or fixture.get("match_id") or row.get("id"))
        pair = [native_id(_map(fixture.get(side)).get("id") or fixture.get(side + "_id"))
                for side in ("player1", "player2")]
        identities["event_id_valid" if event_id else "event_id_missing_or_invalid"] += 1
        pair_valid = bool(pair[0] and pair[1] and pair[0] != pair[1])
        identities["pair_valid" if pair_valid else "pair_missing_or_invalid"] += 1
        identities["event_and_pair_valid"] += bool(event_id and pair_valid)
        for key in ("edition_id", "season_id", "tournament_id", "tournament_logo_id"):
            identities[key + "_present"] += fixture.get(key) not in (None, "")
            identities[key + "_native"] += bool(native_id(fixture.get(key)))
        stamp = _instant(fixture.get("scheduled_at") or row.get("scheduled_at") or row.get("start_time"))
        identities["aware_schedule"] += stamp is not None
        identities["future_schedule"] += bool(stamp and stamp > now)

        tour = _label(fixture.get("tour"), {"atp", "wta", "itf"})
        surface = normalize_surface(fixture.get("surface")) if isinstance(fixture.get("surface"), str) else "unknown"
        surface = surface if surface in SURFACES else "missing_or_unknown"
        best_of = fixture.get("best_of")
        source = _label(fixture.get("best_of_source"), FORMAT_SOURCES)
        tours[tour] += 1
        surfaces[surface] += 1
        formats[_format(best_of)] += 1
        sources[source] += 1
        categories[_label(fixture.get("competition") or fixture.get("tournament_level"), CATEGORY_LABELS)] += 1
        context_valid = tour in {"atp", "wta"} and surface in SURFACES and type(best_of) is int and best_of in (3, 5)
        normalized["complete_values" if context_valid else "incomplete_values"] += 1
        format_check = infer_best_of(tour=tour, tournament=fixture.get("tournament"),
                                    tournament_level=fixture.get("competition") or fixture.get("tournament_level"),
                                    round_name=fixture.get("round") or fixture.get("round_name"))
        normalized["unsupported_or_unknown_format"] += format_check[0] is None
        if context_valid and source in PROVIDER_SOURCES:
            normalized["complete_provider_format"] += 1
        elif context_valid and source.startswith("inferred_"):
            normalized["complete_reproducible_inference" if format_check == (best_of, source)
                       else "inferred_provenance_mismatch"] += 1
        elif context_valid:
            normalized["complete_values_without_accepted_source"] += 1

        event = _raw_event(row, fixture)
        if event is None:
            strict["raw_provider_event_unavailable"] += 1
        else:
            strict["raw_provider_event_present"] += 1
            tournament = _map(event.get("tournament"))
            unique = _map(tournament.get("uniqueTournament"))
            category = _map(tournament.get("category")) or _map(unique.get("category"))
            categories["provider:" + _label(category.get("name"), CATEGORY_LABELS)] += 1
            raw_surface = event.get("groundType") or event.get("surface") or tournament.get("groundType") or unique.get("groundType")
            try:
                context = _comparison_context(event)
            except (AttributeError, TypeError, ValueError):
                strict["malformed_provider_context"] += 1
            else:
                strict["pass" if context else "rejected"] += 1
                if not context:
                    category_name = _label(category.get("name"), CATEGORY_LABELS)
                    if category_name not in {"atp", "atp challenger", "challenger men", "wta", "wta 125", "wta challenger"}:
                        strict["unsupported_or_missing_category"] += 1
                    if not isinstance(raw_surface, str) or normalize_surface(raw_surface) not in SURFACES:
                        strict["missing_or_unknown_surface"] += 1
                    if explicit_best_of_from_event(event) not in (3, 5):
                        strict["missing_explicit_best_of"] += 1
            identities["raw_event_id_valid"] += bool(native_id(event.get("id")))
            raw_pair = [native_id(_map(event.get(side)).get("id")) for side in ("homeTeam", "awayTeam")]
            identities["raw_pair_valid"] += bool(raw_pair[0] and raw_pair[1] and raw_pair[0] != raw_pair[1])
            identities["raw_and_fixture_event_match"] += bool(event_id and event_id == native_id(event.get("id")))
            identities["raw_and_fixture_pair_match"] += bool(pair_valid and sorted(pair) == sorted(raw_pair))
        for location, owner in (("fixture", fixture), ("raw_provider", event or {})):
            marker = owner.get("_tbt_match_format")
            if not isinstance(marker, dict):
                markers[location + ":missing_or_malformed"] += 1
                continue
            markers[location + ":present"] += 1
            markers[location + ":source:" + _label(marker.get("source"), FORMAT_SOURCES)] += 1
            markers[location + ":status:" + _label(marker.get("status"), {"verified", "inferred", "unknown", "conflict"})] += 1
            markers[location + ":best_of:" + _format(marker.get("best_of"))] += 1
        counts["fixture_explicit_format_field"] += any(key in fixture for key in ("bestOf", "best_of", "setsToPlay", "sets_to_play"))
        counts["raw_explicit_best_of"] += bool(event and explicit_best_of_from_event(event) in (3, 5))

    return {
        "status": "ok", "upcoming_count": len(rows), "rows": dict(counts),
        "root_known_keys": sorted(set(feed) & ROOT_KEYS), "fixture_key_counts": dict(fields),
        "fixture_key_shapes": [{"keys": list(keys), "count": count} for keys, count in sorted(shapes.items())],
        "categories_known_only": dict(categories), "tours": dict(tours), "surfaces": dict(surfaces),
        "normalized_best_of": dict(formats), "normalized_best_of_source": dict(sources),
        "normalized_context": dict(normalized), "strict_provider_context": dict(strict),
        "identity": dict(identities), "match_format_markers": dict(markers),
    }


def _gh(arguments, *, runner):
    result = runner(["gh", "release", *arguments], check=True, capture_output=True, text=True, timeout=35)
    return result.stdout


def verified_release_feed(cache_directory=DEFAULT_CACHE, *, runner=subprocess.run):
    """Read two release assets only, reusing a cached feed if its digest agrees."""
    release = json.loads(_gh(["view", TAG, "--repo", REPOSITORY, "--json", "assets"], runner=runner))
    assets = {item.get("name") for item in _map(release).get("assets", []) if isinstance(item, dict)}
    if not {MANIFEST, FEED}.issubset(assets):
        raise ValueError("Required canonical release asset missing")
    with tempfile.TemporaryDirectory(prefix="blinq-bracket-context-") as temporary:
        destination = Path(temporary)
        _gh(["download", TAG, "--repo", REPOSITORY, "--pattern", MANIFEST, "--dir", str(destination)], runner=runner)
        manifest_bytes = (destination / MANIFEST).read_bytes()
        manifest = json.loads(manifest_bytes)
        metadata = _map(_map(manifest).get("files")).get(FEED)
        expected = _map(metadata).get("sha256")
        if not isinstance(expected, str) or not re.fullmatch(r"[0-9a-f]{64}", expected):
            raise ValueError("Canonical feed lacks valid SHA256 coverage")
        cached = Path(cache_directory) / FEED
        cached_bytes = cached.read_bytes() if cached.is_file() else None
        reused = cached_bytes is not None and hashlib.sha256(cached_bytes).hexdigest() == expected
        if reused:
            feed_bytes = cached_bytes
        else:
            _gh(["download", TAG, "--repo", REPOSITORY, "--pattern", FEED, "--dir", str(destination)], runner=runner)
            feed_bytes = (destination / FEED).read_bytes()
        if hashlib.sha256(feed_bytes).hexdigest() != expected:
            raise ValueError("Canonical feed checksum mismatch")
        return json.loads(feed_bytes), {
            "repository": REPOSITORY, "tag": TAG, "feed_sha256": expected,
            "manifest_sha256": hashlib.sha256(manifest_bytes).hexdigest(),
            "feed_bytes": len(feed_bytes), "reused_verified_cache": reused,
        }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache-directory", type=Path, default=DEFAULT_CACHE)
    args = parser.parse_args(argv)
    try:
        feed, proof = verified_release_feed(args.cache_directory)
        report = aggregate_context(feed)
        report["source"] = proof
    except Exception as exc:
        # Exception text can contain subprocess output or private source text.
        print("BRACKET_CONTEXT_AUDIT " + json.dumps({"status": "error", "error_type": type(exc).__name__}, sort_keys=True))
        return 1
    print("BRACKET_CONTEXT_AUDIT " + json.dumps(report, sort_keys=True))
    return 0 if report["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
