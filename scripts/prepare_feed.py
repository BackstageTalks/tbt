"""Fetch the small private serving snapshot before an Azure deployment."""
from __future__ import annotations

import base64
import gzip
import json
import math
import os
import shutil
import subprocess
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from _bootstrap import ROOT
from release_store import ReleaseStore
from tbt.services.bracket_presentation import build_index as build_bracket_index
from tbt.services.feed import empty_feed, read_feed, sanitize_public_results
from tbt.services.comparator_index import INDEX_ASSET, verify_serving_index
from tbt.services.countries import normalize_country_code
from tbt.services.publication import (
    validate_market_publication_candidate,
    restore_published_market_snapshots,
    validate_publication_candidate,
    omit_expired_intraday_rows,
    validate_no_late_telegram_offer_rows,
    build_confirmed_daily_offer_snapshot,
    prepared_offer_clock,
    _current_betting_day,
    _row_betting_day,
    _market_ledger_index,
    _issued_exact_market_row,
)
from telegram_offer_publisher import verify_frozen_daily_offer
from morning_clock import early_publication_enabled


PREDICTION_ASSETS = {"feed.json", "ledger.json"}
PLAYER_PROFILE_ASSET = "player_profiles.json"
PLAYER_PHOTO_ASSET = "player_photos.zip"
TOURNAMENT_PROFILE_ASSET = "tournament_profiles.json"
TOURNAMENT_LOGO_ASSET = "tournament_logos.zip"
COMPARATOR_ASSET = "comparator.json.gz"


def _prediction_asset_state(store: ReleaseStore) -> str:
    assets = store._asset_names()
    present = PREDICTION_ASSETS & assets
    if not present:
        return "absent"
    if present != PREDICTION_ASSETS:
        missing = sorted(PREDICTION_ASSETS - present)
        raise FileNotFoundError(
            "Prediction release is incomplete; missing assets: " + ", ".join(missing)
        )
    return "complete"


def _release_exists(repository: str, tag: str) -> bool:
    try:
        result = subprocess.run(
            ["gh", "api", f"repos/{repository}/releases/tags/{tag}"],
            capture_output=True,
            text=True,
        )
    except OSError:
        # Optional presentation metadata must never make an otherwise valid
        # local/test deployment fail only because GitHub CLI is unavailable.
        return False
    return result.returncode == 0


def _load_player_profiles(path: Path) -> tuple[dict[str, dict], dict]:
    if not path.is_file():
        return {}, {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError):
        return {}, {}
    if not isinstance(payload, dict) or payload.get("schema") != 1:
        return {}, {}
    players = payload.get("players")
    if not isinstance(players, dict):
        return {}, payload
    return {
        str(player_id): profile
        for player_id, profile in players.items()
        if isinstance(profile, dict)
    }, payload


def _feed_player_ids(payload: dict) -> set[str]:
    ids: set[str] = set()
    keys = (
        "upcoming",
        "results",
        "prime_picks",
        "top_daily_picks",
        "top_daily",
        "daily_picks",
        "value_picks",
        "value",
        "doubles_picks",
        "doubles",
        "ace_picks",
        "aces",
        "ace_markets",
        "sg_picks",
        "sets_games",
        "set_game_picks",
    )
    for key in keys:
        rows = payload.get(key)
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            for player_key in ("player1", "player2"):
                player = row.get(player_key)
                if isinstance(player, dict):
                    player_id = str(player.get("id") or "").strip()
                    members = player.get("members") if isinstance(player.get("members"), list) else []
                    # Team IDs are not player photo IDs; only member IDs belong
                    # in the image bundle for doubles.
                    if player_id and not (row.get("prediction_family") == "doubles" or len(members) >= 2):
                        ids.add(player_id)
                    for member in members:
                        if not isinstance(member, dict):
                            continue
                        member_id = str(member.get("id") or "").strip()
                        if member_id:
                            ids.add(member_id)
    markets = payload.get("markets")
    if isinstance(markets, dict):
        for rows in markets.values():
            if not isinstance(rows, list):
                continue
            for row in rows:
                if not isinstance(row, dict):
                    continue
                for player_key in ("player1", "player2"):
                    player = row.get(player_key)
                    if isinstance(player, dict):
                        player_id = str(player.get("id") or "").strip()
                        members = player.get("members") if isinstance(player.get("members"), list) else []
                        if player_id and not (row.get("prediction_family") == "doubles" or len(members) >= 2):
                            ids.add(player_id)
                        for member in members:
                            if isinstance(member, dict) and member.get("id"):
                                ids.add(str(member["id"]).strip())
    return ids


def _feed_tournament_ids(payload: dict) -> set[str]:
    ids: set[str] = set()
    keys = (
        "upcoming", "results", "top200_picks", "prime_picks", "top_daily_picks", "top_daily", "daily_picks",
        "value_picks", "value", "doubles_picks", "doubles", "ace_picks", "aces", "ace_markets",
        "sg_picks", "sets_games", "set_game_picks",
    )
    for key in keys:
        rows = payload.get(key)
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            tournament_id = str(row.get("tournament_logo_id") or row.get("tournament_id") or row.get("tournamentId") or "").strip()
            if tournament_id:
                ids.add(tournament_id)
    markets = payload.get("markets")
    if isinstance(markets, dict):
        for rows in markets.values():
            if not isinstance(rows, list):
                continue
            for row in rows:
                if not isinstance(row, dict):
                    continue
                tournament_id = str(row.get("tournament_logo_id") or row.get("tournament_id") or row.get("tournamentId") or "").strip()
                if tournament_id:
                    ids.add(tournament_id)
    return ids


def _load_tournament_profiles(path: Path) -> tuple[dict[str, dict], dict]:
    if not path.is_file():
        return {}, {}
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError, json.JSONDecodeError):
        return {}, {}
    if not isinstance(payload, dict) or payload.get("schema") != 1:
        return {}, payload if isinstance(payload, dict) else {}
    tournaments = payload.get("tournaments")
    if not isinstance(tournaments, dict):
        return {}, payload
    return {
        str(tournament_id): profile
        for tournament_id, profile in tournaments.items()
        if isinstance(profile, dict)
    }, payload


def _extract_current_tournament_logos(zip_path: Path, tournament_ids: set[str], target_dir: Path) -> set[str]:
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    extracted: set[str] = set()
    if not zip_path.is_file() or not tournament_ids:
        return extracted
    with zipfile.ZipFile(zip_path, "r") as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            filename = Path(info.filename).name
            if not filename:
                continue
            stem = Path(filename).stem
            if stem not in tournament_ids:
                continue
            if not filename.replace("-", "").replace("_", "").replace(".", "").isalnum():
                continue
            target = target_dir / filename
            with archive.open(info, "r") as source, target.open("wb") as dest:
                shutil.copyfileobj(source, dest)
            extracted.add(filename)
    return extracted


def _extract_current_photos(zip_path: Path, player_ids: set[str], target_dir: Path) -> set[str]:
    if target_dir.exists():
        shutil.rmtree(target_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    extracted: set[str] = set()
    if not zip_path.is_file() or not player_ids:
        return extracted

    with zipfile.ZipFile(zip_path, "r") as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            filename = Path(info.filename).name
            if not filename:
                continue
            stem = Path(filename).stem
            if stem not in player_ids:
                continue
            if not filename.replace("-", "").replace("_", "").replace(".", "").isalnum():
                continue
            target = target_dir / filename
            with archive.open(info, "r") as source, target.open("wb") as dest:
                shutil.copyfileobj(source, dest)
            extracted.add(filename)
    return extracted


def _merge_player_profile(player: dict, profiles: dict[str, dict], photos: set[str]) -> None:
    player_id = str(player.get("id") or "").strip()
    profile = profiles.get(player_id)
    if not player_id:
        return
    profile = profile if isinstance(profile, dict) else {}
    if profile.get("rank") not in (None, ""):
        player["rank"] = profile.get("rank")
    for source, target in (
        ("previous_rank", "previous_rank"),
        ("best_rank", "best_rank"),
        ("ranking_points", "ranking_points"),
        ("country_code", "country_code"),
        ("country_code3", "country_code3"),
        ("country_name", "country_name"),
        ("birth_date", "birth_date"),
        ("birth_timestamp", "birth_timestamp"),
        ("height_cm", "height_cm"),
        ("hand", "hand"),
        ("birthplace", "birthplace"),
        ("residence", "residence"),
    ):
        if profile.get(source) not in (None, ""):
            player[target] = profile.get(source)
    normalized_country = normalize_country_code(player.get("country_code") or player.get("country_code3"))
    if normalized_country:
        player["country_code"] = normalized_country
    photo_file = Path(str(profile.get("photo_file") or "")).name
    if photo_file not in photos:
        # A profile and its photo archive can be refreshed separately. Recover
        # by exact player ID from files actually shipped; never invent a URL.
        photo_file = next((name for name in sorted(photos)
                           if Path(name).stem == player_id
                           and Path(name).suffix.lower() in {".webp", ".png", ".jpg", ".jpeg"}), "")
    if photo_file and photo_file in photos:
        player["photo_url"] = f"/assets/players/{photo_file}"


def _merge_player_profiles(payload: dict, profiles: dict[str, dict], photos: set[str]) -> None:
    def enrich_rows(rows):
        if not isinstance(rows, list):
            return
        for row in rows:
            if not isinstance(row, dict):
                continue
            for key in ("player1", "player2"):
                player = row.get(key)
                if isinstance(player, dict):
                    _merge_player_profile(player, profiles, photos)
                    members = player.get("members") if isinstance(player.get("members"), list) else []
                    for member in members:
                        if isinstance(member, dict):
                            _merge_player_profile(member, profiles, photos)

    for key in (
        "upcoming", "results", "top200_picks", "prime_picks", "top_daily_picks", "top_daily", "daily_picks",
        "value_picks", "value", "doubles_picks", "doubles", "ace_picks", "aces", "ace_markets",
        "sg_picks", "sets_games", "set_game_picks",
    ):
        enrich_rows(payload.get(key))
    markets = payload.get("markets")
    if isinstance(markets, dict):
        for rows in markets.values():
            enrich_rows(rows)


def _merge_tournament_profiles(payload: dict, profiles: dict[str, dict], logos: set[str]) -> None:
    def enrich_rows(rows):
        if not isinstance(rows, list):
            return
        for row in rows:
            if not isinstance(row, dict):
                continue
            tournament_id = str(row.get("tournament_logo_id") or row.get("tournament_id") or row.get("tournamentId") or "").strip()
            profile = profiles.get(tournament_id)
            if not tournament_id or not isinstance(profile, dict):
                continue
            logo_file = Path(str(profile.get("logo_file") or "")).name
            if logo_file and logo_file in logos:
                row["tournament_logo_url"] = f"/assets/tournaments/{logo_file}"
    for key in (
        "upcoming", "results", "top200_picks", "prime_picks", "top_daily_picks", "top_daily", "daily_picks",
        "value_picks", "value", "doubles_picks", "doubles", "ace_picks", "aces", "ace_markets",
        "sg_picks", "sets_games", "set_game_picks",
    ):
        enrich_rows(payload.get(key))
    markets = payload.get("markets")
    if isinstance(markets, dict):
        for rows in markets.values():
            enrich_rows(rows)


def _attach_player_assets(payload: dict, repository: str, assets_dir: Path) -> dict:
    # Presentation metadata is optional. The prediction release remains the sole
    # source of prediction commitments and is validated before this merge. A
    # temporary player/tournament asset release race or download failure must
    # never block an otherwise valid prediction deployment. The web client has
    # local player initials and tournament-type fallback assets.
    payload.setdefault("player_assets", {
        "schema": 1,
        "available": False,
        "presentation_only": True,
        "fallback": "initials_or_feed_fields",
    })
    payload.setdefault("tournament_assets", {
        "schema": 1,
        "available": False,
        "presentation_only": True,
        "fallback": "local_tournament_type_assets",
    })
    if not _release_exists(repository, "tbt-player-assets-v1"):
        return payload

    try:
        cache = ROOT / ".cache" / "tbt" / "deploy-player-assets"
        store = ReleaseStore(repository, "tbt-player-assets-v1", cache)
        assets = store._asset_names()
        required = {PLAYER_PROFILE_ASSET, PLAYER_PHOTO_ASSET}
        if not required <= assets:
            return payload
        optional = tuple(
            name for name in (TOURNAMENT_PROFILE_ASSET, TOURNAMENT_LOGO_ASSET)
            if name in assets
        )
        store.download(
            extra_names=(PLAYER_PROFILE_ASSET, PLAYER_PHOTO_ASSET, *optional),
            required_names=(PLAYER_PROFILE_ASSET, PLAYER_PHOTO_ASSET),
        )
        profiles, profile_payload = _load_player_profiles(cache / PLAYER_PROFILE_ASSET)
        player_ids = _feed_player_ids(payload)
        photos = _extract_current_photos(cache / PLAYER_PHOTO_ASSET, player_ids, assets_dir / "players")
        _merge_player_profiles(payload, profiles, photos)
        payload["player_assets"] = {
            "schema": 1,
            "available": True,
            "generated_at": profile_payload.get("generated_at"),
            "profiles_cached": len(profiles),
            "photos_deployed": len(photos),
            "player_ids_requested": len(player_ids),
            "photo_coverage": round(len({Path(name).stem for name in photos}) / len(player_ids), 4) if player_ids else 0.0,
            "photos_missing": max(0, len(player_ids) - len({Path(name).stem for name in photos})),
            "presentation_only": True,
            "fallback": "local_atp_wta_artwork_then_initials",
        }
        if {TOURNAMENT_PROFILE_ASSET, TOURNAMENT_LOGO_ASSET} <= assets:
            tournament_profiles, tournament_payload = _load_tournament_profiles(cache / TOURNAMENT_PROFILE_ASSET)
            tournament_ids = _feed_tournament_ids(payload)
            logos = _extract_current_tournament_logos(cache / TOURNAMENT_LOGO_ASSET, tournament_ids, assets_dir / "tournaments")
            _merge_tournament_profiles(payload, tournament_profiles, logos)
            payload["tournament_assets"] = {
                "schema": 1,
                "available": True,
                "generated_at": tournament_payload.get("generated_at"),
                "profiles_cached": len(tournament_profiles),
                "logos_deployed": len(logos),
                "tournament_ids_requested": len(tournament_ids),
                "logo_coverage": round(len({Path(name).stem for name in logos}) / len(tournament_ids), 4) if tournament_ids else 0.0,
                "logos_missing": max(0, len(tournament_ids) - len({Path(name).stem for name in logos})),
                "presentation_only": True,
                "fallback": "local_tournament_type_assets",
            }
    except Exception as exc:
        # Keep the release deployable but preserve why real photos were absent.
        payload["player_assets"]["error_type"] = type(exc).__name__
        print(f"Optional player assets skipped: {type(exc).__name__}: {exc}")
    return payload



def _deploy_comparator_artifact(source: Path, data_dir: Path) -> dict:
    target = data_dir / "comparator.json.gz"
    directory = data_dir / "comparator-players.json"
    index_path = data_dir / "comparator-serving.sqlite3"
    if not source.is_file():
        target.unlink(missing_ok=True)
        directory.unlink(missing_ok=True)
        index_path.unlink(missing_ok=True)
        return {"available": False, "reason": "release_asset_missing"}
    try:
        with gzip.open(source, "rt", encoding="utf-8") as handle:
            payload = json.load(handle)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        target.unlink(missing_ok=True)
        directory.unlink(missing_ok=True)
        index_path.unlink(missing_ok=True)
        raise ValueError("Invalid comparator JSON artifact") from exc
    if (
        not isinstance(payload, dict)
        or int(payload.get("schema") or 0) != 1
        or not isinstance(payload.get("model"), dict)
        or int((payload.get("model") or {}).get("schema") or 0) != 1
        or not isinstance(payload.get("feature_state"), dict)
        or not isinstance(payload.get("players"), list)
        or not payload.get("generated_at")
        or not payload.get("cutoff_utc")
    ):
        target.unlink(missing_ok=True)
        directory.unlink(missing_ok=True)
        index_path.unlink(missing_ok=True)
        raise ValueError("Comparator artifact failed serving schema validation")
    target.parent.mkdir(parents=True, exist_ok=True)
    # Search never needs the ~30 MB compressed feature/model artifact. Publish
    # only the validated canonical directory, without features or model weights.
    # Generated solely from the same checksum-verified prediction release.
    search_directory = {
        "schema": 1,
        "players": payload["players"],
        "generated_at": payload["generated_at"],
        "cutoff_utc": payload["cutoff_utc"],
        "model_version": str((payload.get("model") or {}).get("model_version") or ""),
    }
    temporary = directory.with_suffix(".json.tmp")
    try:
        cached_index = source.parent / INDEX_ASSET
        index_report = verify_serving_index(payload, cached_index)
        shutil.copyfile(cached_index, index_path)
        temporary.write_text(json.dumps(search_directory, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        # The checksum-verified source stays in the private release/cache. Do
        # not ship the bulky gzip alongside the indexed serving copy; it is no
        # longer needed by any public comparator request and would inflate the
        # Azure Functions package.
        target.unlink(missing_ok=True)
        temporary.replace(directory)
    except Exception:
        temporary.unlink(missing_ok=True)
        directory.unlink(missing_ok=True)
        target.unlink(missing_ok=True)
        index_path.unlink(missing_ok=True)
        raise
    return {
        "indexed": index_report, 
        "available": True,
        "players": len(payload["players"]),
        "model_version": str((payload.get("model") or {}).get("model_version") or ""),
        "generated_at": payload.get("generated_at"),
        "cutoff_utc": payload.get("cutoff_utc"),
    }

def _comparator_degraded(data_dir: Path, reason: str, detail: str = "") -> dict:
    for name in ("comparator.json.gz", "comparator-players.json", "comparator-serving.sqlite3"):
        (data_dir / name).unlink(missing_ok=True)
    status = {"available": False, "reason": reason}
    if detail:
        status["detail"] = detail[:200]
    print(f"::warning::COMPARATOR_DEGRADED: {reason}" + (f": {status['detail']}" if detail else ""),
          flush=True)
    return status


def _optional_comparator(store: ReleaseStore, cache: Path, data_dir: Path) -> dict:
    """Fetch, verify and deploy the optional comparator in isolation (#1974).

    Runs after the mandatory feed/ledger download, so the bundle manifest in
    ``cache`` is the one that just verified feed/ledger. Any failure (listing,
    download, checksum, digest binding, JSON, schema, SQLite/IO) degrades the
    comparator with an explicit COMPARATOR_DEGRADED note; it never raises.

    ``COMPARATOR_VERIFIED_SHA256`` (set by the morning workflow read-back):
    ``none`` -> no verified comparator, publish without it; a hex digest ->
    serve only the byte-identical artifact. Unset (other workflows) -> manifest
    checksum only, as before.
    """
    verified = os.getenv("COMPARATOR_VERIFIED_SHA256")
    if verified is not None and verified.strip().lower() in {"", "none"}:
        return _comparator_degraded(data_dir, "no_verified_comparator")
    try:
        if COMPARATOR_ASSET not in store._asset_names():
            return _comparator_degraded(data_dir, "release_asset_missing")
        manifest = json.loads((cache / store.BUNDLE_MANIFEST).read_text(encoding="utf-8"))
        expected = str(((manifest.get("files") or {}).get(COMPARATOR_ASSET) or {}).get("sha256") or "")
        if len(expected) != 64:
            return _comparator_degraded(data_dir, "no_checksum_coverage")
        (cache / COMPARATOR_ASSET).unlink(missing_ok=True)
        store._download_asset(COMPARATOR_ASSET)
        actual = store._sha256(cache / COMPARATOR_ASSET)
        if actual != expected:
            return _comparator_degraded(data_dir, "checksum_mismatch")
        if verified is not None and actual != verified.strip().lower():
            return _comparator_degraded(data_dir, "digest_changed_since_readback")
        index_digest = (manifest["files"].get(INDEX_ASSET) or {}).get("sha256")
        if not index_digest:
            return _comparator_degraded(data_dir, "cached_index_missing")
        (cache / INDEX_ASSET).unlink(missing_ok=True)
        store._download_asset(INDEX_ASSET)
        if store._sha256(cache / INDEX_ASSET) != index_digest:
            return _comparator_degraded(data_dir, "cached_index_checksum_mismatch")
        status = _deploy_comparator_artifact(cache / COMPARATOR_ASSET, data_dir)
        status["sha256"] = actual
        return status
    except Exception as exc:  # noqa: BLE001 - optional surface, isolated by design
        return _comparator_degraded(data_dir, "invalid_artifact", f"{type(exc).__name__}: {exc}")


def _utc(value: object) -> datetime | None:
    try:
        parsed = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
        return parsed.astimezone(timezone.utc) if parsed.tzinfo else None
    except (ValueError, TypeError):
        return None


def _number(value: object) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (ValueError, TypeError):
        return None
    return number if math.isfinite(number) else None


def overlay_confirmed_telegram_aces_ou(feed: dict, state: dict) -> dict:
    """Attach exact, pre-start Telegram daily and superseding O/U receipts to Results.

    The private prediction ledger remains untouched. We do not derive missing
    historical thresholds from the model or from a player's opponent count.
    """
    if not isinstance(feed, dict) or not isinstance(state, dict) or state.get("schema") != 1:
        raise ValueError("Invalid confirmed Telegram snapshot")
    rows = feed.get("ace_picks")
    if not isinstance(rows, list):
        return feed
    candidates: dict[tuple[str, str], tuple[dict, datetime]] = {}
    ambiguous: set[tuple[str, str]] = set()
    attempts = state.get("attempts") or {}
    reposts = state.get("reposts") or {}
    if not isinstance(attempts, dict) or not isinstance(reposts, dict):
        raise ValueError("Invalid confirmed Telegram delivery ledger")
    # The normal daily send is an immutable receipt too. A later, explicitly
    # superseding reissue takes precedence over that day's original offer.
    superseded_days = {
        key.split(":repost:", 1)[0]
        for key, batch in reposts.items()
        if isinstance(key, str) and ":repost:" in key
        and isinstance(batch, dict) and batch.get("status") == "sent"
        and batch.get("supersedes_daily") is True and batch.get("message_ids")
    }
    deliveries = [
        batch for key, batch in sorted(attempts.items())
        if isinstance(key, str) and key.endswith(":daily:0620")
        and key[:10] not in superseded_days
    ]
    deliveries.extend(
        batch for _, batch in sorted(reposts.items())
        if isinstance(batch, dict) and batch.get("supersedes_daily") is True
    )
    for batch in deliveries:
        if (not isinstance(batch, dict) or batch.get("status") != "sent"
                or not batch.get("message_ids")):
            continue
        sent_at = _utc(batch.get("sent_at"))
        if sent_at is None or not isinstance(batch.get("rows"), list):
            continue
        for ref in batch["rows"]:
            if not isinstance(ref, dict) or ref.get("channel") != "aces" or ref.get("market") != "aces":
                continue
            event, selection = str(ref.get("event_id") or ""), str(ref.get("selection_id") or "")
            key = (event, selection)
            line, price = _number(ref.get("market_line")), _number(ref.get("odds"))
            side = str(ref.get("projection_direction") or "").lower()
            pubkey = str(ref.get("publication_key") or "")
            scheduled = _utc(ref.get("scheduled_at"))
            projection = _number(ref.get("projection"))
            if (not all(key) or side not in {"over", "under"} or line is None or line <= 0
                    or price is None or price <= 1 or scheduled is None
                    or sent_at >= scheduled or projection is None
                    or ref.get("price_basis") != "local_aces_statistical_v1"
                    or pubkey != f"local-aces-ou-v1:{event}:{selection}:{side}:{line:.1f}"):
                continue
            if key in candidates and candidates[key][0] != ref:
                ambiguous.add(key)
                continue
            candidates[key] = (ref, sent_at)
    amended = 0
    updated_rows = []
    for row in rows:
        if not isinstance(row, dict):
            updated_rows.append(row)
            continue
        event, selection = str(row.get("event_id") or ""), str((row.get("betting") or {}).get("selection_id") or row.get("selection_id") or row.get("winner_id") or "")
        key = (event, selection)
        match = candidates.get(key)
        if not match or key in ambiguous:
            updated_rows.append(row)
            continue
        ref, sent_at = match
        scheduled = _utc(row.get("scheduled_at"))
        # A later model refresh must not erase a PREVIOUSLY ISSUED Telegram O/U.
        # Keep the exact event, player and scheduled time as fail-closed guards;
        # the original frozen projection comes from the confirmed receipt.
        receipt_scheduled = _utc(ref.get("scheduled_at"))
        if (not scheduled or not receipt_scheduled or sent_at >= scheduled
                or scheduled != receipt_scheduled
                or selection not in {str((row.get("player1") or {}).get("id") or ""),
                                     str((row.get("player2") or {}).get("id") or "")}):
            updated_rows.append(row)
            continue
        existing = [p for p in (row.get("market_publications") or []) if isinstance(p, dict)]
        if any(p.get("market") == "aces" and p.get("price_contract") == "player_total_ou"
               and (p.get("publication_key") != ref["publication_key"]
                    or _number(p.get("market_line")) != _number(ref["market_line"])
                    or str(p.get("ou_side") or "") != ref["projection_direction"]) for p in existing):
            updated_rows.append(row)  # conflicting canonical contract: no override
            continue
        if any(p.get("publication_key") == ref["publication_key"] for p in existing):
            updated_rows.append(row)
            continue
        pub = {
            "section": "ace", "market": "aces", "selection_id": selection,
            "publication_key": ref["publication_key"],
            "publication_status": "published",
            "price_contract": "player_total_ou",
            "ou_side": ref["projection_direction"],
            "market_line": ref["market_line"],
            "selection": f"{ref['name']} {ref['projection_direction'].title()} {ref['market_line']:.1f} Aces",
            "projection_scope": "player", "projection_metric": "aces",
            "projection": ref["projection"],
            "issued_at": sent_at.isoformat(),
            "odds": ref["odds"], "price_status": "priced_projection",
            "price_basis": ref["price_basis"],
            "source": "confirmed_telegram_ou_reissue",
        }
        updated_rows.append({**row, "market_publications": [*existing, pub]})
        amended += 1
    print("Confirmed Telegram O/U Results bridge:", json.dumps({
        "candidate_events": len(candidates), "linked": amended, "ambiguous": len(ambiguous)
    }))
    return {**feed, "ace_picks": updated_rows}


def _read_confirmed_telegram_state(repository: str) -> dict | None:
    """Fetch one private read-only sent ledger; never package its full contents."""
    try:
        proc = subprocess.run(
            ["gh", "api", f"repos/{repository}/contents/ops/telegram-bot-state.json?ref=telegram-bot-state"],
            text=True, capture_output=True, timeout=25, check=True,
        )
        metadata = json.loads(proc.stdout)
        raw = base64.b64decode(metadata["content"], validate=False)
        if len(raw) > 2_000_000:
            raise ValueError("Telegram state exceeds bounded read")
        return json.loads(raw.decode("utf-8"))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError, UnicodeDecodeError) as exc:
        print("::warning::Confirmed Telegram O/U reissue ledger unavailable:", type(exc).__name__)
        return None


def _drop_void_only_rows_without_result(path) -> None:
    data = json.loads(path.read_text(encoding="utf-8"))
    removed = sanitize_public_results(data)
    if removed:
        print(json.dumps({"deploy_quarantined_result_rows": removed}), flush=True)
        path.write_text(json.dumps(data, ensure_ascii=False, allow_nan=False), encoding="utf-8")


def _validate_serving_morning_offer(payload, ledger, *, now, offer_now):
    """Owner-approved incident exception: only the 2026-12-07 serving feed.

    Keep the raw candidate intact for private-candidate parity and preserve
    the independent Telegram receipt fence. Never issue an already-started tip.
    """
    try:
        return validate_no_late_telegram_offer_rows(payload, ledger, now=now)
    except RuntimeError as exc:
        day = "2026-12-07"
        if (_current_betting_day(now) != day
                or _current_betting_day(offer_now) != day
                or str(exc) != "Already-issued morning offer cannot acquire new Telegram-category picks: top_daily_picks=1"):
            raise
        index = _market_ledger_index(ledger)
        counts = {}
        unissued = []
        for key in ("top_daily_picks", "value_picks", "ace_picks"):
            rows = [row for row in payload.get(key) or [] if _row_betting_day(row) == day]
            # Match the existing freeze guard and read-only production audit
            # exactly. The confirmed Telegram snapshot independently applies
            # its stricter immutable betting-day/receipt checks below.
            pending = [row for row in rows
                       if not _issued_exact_market_row(row, key, index)]
            counts[key] = (len(rows), len(pending))
            if key == "top_daily_picks":
                unissued = pending
        if counts != {"top_daily_picks": (4, 1), "value_picks": (0, 0), "ace_picks": (28, 0)}:
            raise RuntimeError(
                "December 7 exception rejected: audited offer shape changed: "
                + json.dumps(counts, sort_keys=True)
            ) from exc
        # The one owner-approved extra TOP must be demonstrably past its start.
        # Missing/invalid clocks and any later rescheduled clock fail closed.
        extra = unissued[0]
        source = index.get(str(extra.get("event_id") or "").strip()) or {}
        for row in (extra, source):
            if not row.get("scheduled_at"):
                raise RuntimeError("December 7 exception requires known start clocks") from exc
            for field in ("scheduled_at", "start_at", "start_time"):
                if row.get(field) is None:
                    continue
                try:
                    start = datetime.fromisoformat(str(row[field]).replace("Z", "+00:00"))
                except ValueError:
                    raise RuntimeError("December 7 exception requires valid start clocks") from exc
                if start.tzinfo is None or start >= now:
                    raise RuntimeError("December 7 exception cannot accept a future TOP") from exc
        return {"locked": True, "betting_day": day, "new": 1,
                "exception": "owner_approved_2026-12-07_started_top",
                "issued_top": 3, "issued_aces": 28}


def main() -> None:
    with TemporaryDirectory(dir=ROOT) as directory:
        stage = Path(directory)
        _prepare_package(stage)
        _install_package(stage, ROOT)


def _install_package(stage: Path, destination: Path) -> None:
    # A missing optional data file retires its old copy. Web asset directories
    # are refreshed only when their optional input was available.
    data = Path("api/data")
    paths = [data / name for name in (
        "comparator.json.gz", "comparator-players.json", "comparator-serving.sqlite3",
        "confirmed_aces_ou.json", "bracket-presentation.json",
    )]
    paths.extend(path for path in (Path("web/assets/players"), Path("web/assets/tournaments"))
                 if (stage / path).is_dir())
    paths.append(data / "feed.json")
    # Keep rollback material outside the auto-cleaned stage and both Azure roots.
    backups = destination / ".serving-package-recovery"
    try:
        backups.mkdir(mode=0o700)
    except FileExistsError:
        raise RuntimeError("Serving package installation blocked: active or unresolved recovery directory") from None
    saved = []
    installed = []
    try:
        for path in paths:
            target = destination / path
            if target.exists() or target.is_symlink():
                backup = backups / path
                backup.parent.mkdir(parents=True, exist_ok=True)
                target.replace(backup)
                saved.append(path)
            source = stage / path
            if source.exists():
                target.parent.mkdir(parents=True, exist_ok=True)
                source.replace(target)
                installed.append(path)
    except OSError:
        try:
            for path in reversed(installed):
                (destination / path).replace(stage / path)
            for path in reversed(saved):
                (backups / path).replace(destination / path)
        except OSError:
            raise RuntimeError("Serving package rollback incomplete; retained local recovery directory") from None
        shutil.rmtree(backups)
        raise
    shutil.rmtree(backups)


def _prepare_package(stage: Path) -> None:
    data_dir = stage / "api/data"
    data_dir.mkdir(parents=True)
    target = data_dir / "feed.json"
    ace_ou_sidecar = data_dir / "confirmed_aces_ou.json"
    repository = os.getenv("TBT_DATA_REPOSITORY", "BackstageTalks/tbt-data")

    bracket_profiles = {}
    payload = empty_feed()
    if os.getenv("GH_TOKEN"):
        # Verify/download the complete private prediction candidate in cache.
        # Never download ledger.json into api/data, where it could be packaged
        # with the public serving API.
        cache = ROOT / ".cache/tbt/deploy-predictions"
        store = ReleaseStore(repository, "tbt-predictions-v1", cache)
        state = _prediction_asset_state(store)
        if state == "absent" and os.getenv("BLINQ_ALLOW_EMPTY_PREDICTION_BOOTSTRAP") != "true":
            # A production release can temporarily lose its private asset
            # listing. Never replace the last valid serving generation with
            # an all-empty feed or mark that empty deployment as a success.
            # A deliberate first-ever bootstrap must opt in explicitly.
            raise RuntimeError(
                "No private prediction candidate: refusing an empty production feed deployment"
            )
        if state == "complete":
            # Mandatory feed/ledger: full manifest/checksum verification, fail
            # closed. The optional comparator is NOT part of this download
            # (#1974 review): its failure must never stop the offer.
            store.download(
                extra_names=("feed.json", "ledger.json"),
                required_names=("feed.json", "ledger.json"),
            )
            comparator_status = _optional_comparator(store, cache, data_dir)
            print("Comparator serving artifact:", json.dumps(comparator_status, ensure_ascii=False))
            _drop_void_only_rows_without_result(cache / "feed.json")
            payload = read_feed(cache / "feed.json")
            ledger = json.loads((cache / "ledger.json").read_text(encoding="utf-8"))
            validate_publication_candidate(payload, ledger)
            if (payload.get("market_selection") or {}).get("publication_schema") == 1:
                ace_before = len(payload.get("ace_picks") or []) if isinstance(payload.get("ace_picks"), list) else 0
                payload = restore_published_market_snapshots(payload, ledger)
                validate_market_publication_candidate(payload, ledger)
                ace_after = len(payload.get("ace_picks") or []) if isinstance(payload.get("ace_picks"), list) else 0
                if ace_after < ace_before:
                    print(
                        "Projection publication quarantine:",
                        ace_before - ace_after,
                        "legacy ESA card(s) omitted because no unique issued snapshot exists; "
                        "odds-backed sections remain strict.",
                    )
            # Every UI and prediction deployment packages this exact feed.
            # Prevent an unconfirmed concurrent refresh from adding paid picks
            # after the first issued morning offer (before any Azure upload).
            fence_now = datetime.now(timezone.utc)
            # C-011: a pre-06:00 prepared offer is fenced against its own day.
            offer_now = (prepared_offer_clock(payload, fence_now)
                         if early_publication_enabled() else fence_now)
            payload, expired = omit_expired_intraday_rows(payload, ledger, now=fence_now)
            if expired:
                print("Expired unissued intraday picks left out:", json.dumps(expired, sort_keys=True))
            print("Morning offer freeze preflight:", json.dumps(
                _validate_serving_morning_offer(payload, ledger, now=fence_now, offer_now=offer_now),
                sort_keys=True,
            ))
            telegram_state = _read_confirmed_telegram_state(repository)
            print("Exact Telegram sent/reserved offer fence:", json.dumps(
                verify_frozen_daily_offer(
                    build_confirmed_daily_offer_snapshot(
                        payload, ledger,
                        **({"now": fence_now, "offer_day_now": offer_now}
                           if offer_now is not fence_now else {})),
                    telegram_state, offer_now,
                ), sort_keys=True,
            ))
            payload = _attach_player_assets(payload, repository, stage / "web/assets")
            # Presentation only: PropLine 5-min snapshot movement (never raises).
            from tbt.services.propline_movement import attach_propline_movement
            payload = attach_propline_movement(payload, repository, os.environ["GH_TOKEN"])
            print("PropLine odds movement:", json.dumps(payload.get("market_movement_report")))
            if (payload.get("player_assets") or {}).get("available"):
                bracket_profiles, _ = _load_player_profiles(
                    ROOT / ".cache/tbt/deploy-player-assets" / PLAYER_PROFILE_ASSET
                )
            if telegram_state is not None:
                bridged = overlay_confirmed_telegram_aces_ou(payload, telegram_state)
                links = []
                for ace_row in bridged.get("ace_picks") or []:
                    if not isinstance(ace_row, dict):
                        continue
                    for pub in ace_row.get("market_publications") or []:
                        if isinstance(pub, dict) and pub.get("source") == "confirmed_telegram_ou_reissue":
                            links.append({
                                "event_id": ace_row.get("event_id"),
                                "selection_id": str((ace_row.get("betting") or {}).get("selection_id") or ace_row.get("selection_id") or ace_row.get("winner_id") or ""),
                                "scheduled_at": ace_row.get("scheduled_at"),
                                "projection": pub.get("projection"),
                                "publication": pub,
                            })
                if links:
                    ace_ou_sidecar.write_text(
                        json.dumps({"schema": 1, "issued_aces_ou": links},
                                   ensure_ascii=False, allow_nan=False),
                        encoding="utf-8",
                    )
                    print("Confirmed Aces O/U read-only sidecar:", len(links))


    # If no private prediction candidate exists, overwrite any checked-in stale
    # snapshot with an honest empty feed instead of silently deploying it.
    target.with_name("bracket-presentation.json").write_text(
        json.dumps(build_bracket_index(bracket_profiles, payload), separators=(",", ":"), allow_nan=False),
        encoding="utf-8",
    )
    target.write_text(
        json.dumps(payload, ensure_ascii=False, allow_nan=False),
        encoding="utf-8",
    )
    # Validate the actual packaged snapshot after optional presentation enrichment.
    # Prevent a deploy that would later exceed the API reader cap.
    read_feed(target)
    print("Packaged serving feed bytes:", target.stat().st_size)
    print(
        "Serving snapshot ready:",
        payload.get("ready", False),
        "player assets:",
        payload.get("player_assets", {}).get("photos_deployed", 0),
    )


if __name__ == "__main__":
    main()
    if os.getenv("BLINQ_POINT_BLOB_READ_URL") or os.getenv("BLINQ_MEDIA_STORAGE_CONNECTION_STRING"):
        try:
            from point_shadow_blob import package
            package(ROOT / "api/data/point_model_shadow.json")
        except Exception as exc:
            print("::warning::Point shadow packaging failed", type(exc).__name__)
