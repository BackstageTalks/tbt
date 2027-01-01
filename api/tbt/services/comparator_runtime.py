"""Read-only Match Comparator runtime over a prebuilt JSON artifact."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import math
from typing import Mapping

from ..data.atp_leaderboards import ATP_LEADERBOARD_FEATURE_NAMES, ATPLeaderboardPriors
from ..data.atp_rank_history import ATP_RANK_HISTORY_FEATURE_NAMES, ATPRankHistory
from ..data.player_identity import comparator_name_key
from ..data.wta_rank_history import WTA_RANK_HISTORY_FEATURE_NAMES, WTARankHistory
from ..data.wta_season_stats import WTA_SEASON_FEATURE_NAMES, WTASeasonPriors
from ..models.feature_builder import FeatureBuilder, stats_surface_key
from ..models.portable_model import predict_probability
from .comparator_markets import project_market_state
from ..schemas import MatchRecord


ALLOWED_TOURS = {"atp", "wta"}
ALLOWED_SURFACES = {"hard", "clay", "grass", "indoor_hard"}


class RuntimeComparatorError(ValueError):
    code = "comparator_error"


class RuntimePlayerNotFound(RuntimeComparatorError):
    code = "player_not_found"


class RuntimeAmbiguousPlayer(RuntimeComparatorError):
    code = "ambiguous_player"


class RuntimeArtifactStale(RuntimeComparatorError):
    code = "artifact_stale"


def _parse_time(value) -> datetime:
    result = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    if result.tzinfo is None:
        result = result.replace(tzinfo=timezone.utc)
    return result.astimezone(timezone.utc)


def _players(artifact: Mapping) -> list[dict]:
    rows = artifact.get("players")
    if not isinstance(rows, list):
        raise RuntimeComparatorError("invalid player directory")
    return [row for row in rows if isinstance(row, dict)]


def _initial_query(query: str) -> tuple[str, str] | None:
    tokens = query.split()
    if len(tokens) > 1:
        if len(tokens[0]) == 1:
            return tokens[0], " ".join(tokens[1:])
        if len(tokens[-1]) == 1:
            return tokens[-1], " ".join(tokens[:-1])
    return None


def _abbreviated_name_key(value: object) -> tuple[str, str] | None:
    """Recognize 'Surname F.' and 'F. Surname', never infer a whole identity."""
    tokens = comparator_name_key(value).split()
    if len(tokens) != 2:
        return None
    if len(tokens[0]) == 1 and len(tokens[1]) > 1:
        return tokens[0], tokens[1]
    if len(tokens[1]) == 1 and len(tokens[0]) > 1:
        return tokens[1], tokens[0]
    return None


def _full_name_key(value: object) -> tuple[str, str] | None:
    tokens = comparator_name_key(value).split()
    if len(tokens) < 2 or len(tokens[0]) <= 1 or len(tokens[-1]) <= 1:
        return None
    return tokens[0][0], tokens[-1]


def _safe_abbreviation_target(short: Mapping, full_candidates: list[dict]) -> dict | None:
    """UI-only alias replacement: require a unique full name and second evidence."""
    distinct = {str(item.get("player_id") or ""): item for item in full_candidates}
    distinct.pop("", None)
    if not distinct:
        return None
    # Several IDs may all have *the same complete name*: a canonical provider
    # record and historical fragments. That is a single DISPLAY name, not
    # evidence that the canonical identities/match histories can be merged.
    # If even two different complete names share the initial/surname, do not
    # guess which one the abbreviated row represents (e.g. B. Perez).
    normalized = {comparator_name_key(row.get("name")) for row in distinct.values()}
    if len(normalized) != 1:
        return None
    canonical = [
        row for id_, row in distinct.items() if not id_.startswith("hist-js:")
    ]
    if len(distinct) == 1:
        full = next(iter(distinct.values()))
    elif len(canonical) == 1 and len(canonical) < len(distinct):
        full = canonical[0]
    elif len(canonical) > 1:
        # Same complete display spelling across provider IDs. This is *not*
        # proof of identity: the search result is marked ambiguous below.
        full = canonical[0]
    else:
        return None
    if str(full.get("player_id")) == str(short.get("player_id")):
        return None
    full_name = next(iter(normalized))
    short_aliases = {
        comparator_name_key(alias) for alias in (short.get("aliases") or [])
    }
    alias_evidence = full_name in short_aliases
    try:
        short_rank = int(short.get("rank") or 0)
        full_rank = int(full.get("rank") or 0)
        rank_evidence = short_rank > 0 and full_rank > 0 and abs(short_rank - full_rank) <= 10
    except (TypeError, ValueError, OverflowError):
        rank_evidence = False
    # Historical abbreviated + historical full spelling + canonical full
    # spelling independently corroborate the display label. Ranks across
    # historical/current sources need not be within 10 places.
    historical_full_evidence = (
        str(short.get("player_id") or "").startswith("hist-js:")
        and len(distinct) > 1
        and len(canonical) == 1
    )
    return full if (alias_evidence or rank_evidence or historical_full_evidence
                    or len(canonical) > 1) else None


def search_players(artifact: Mapping, query: str, *, tour: str, limit: int = 12) -> list[dict]:
    tour = str(tour or "").strip().lower()
    key = comparator_name_key(query)
    if tour not in ALLOWED_TOURS or len(key) < 2:
        return []

    initials = _initial_query(key)

    # Build the possible full-name matches from the *entire* directory, not
    # the truncated search page. An abbreviated row may otherwise push out its
    # own complete name when the query is common. Keep distinct canonical IDs.
    full_names: dict[tuple[str, str], list[dict]] = {}
    provider_names: dict[str, list[dict]] = {}
    ranked = []
    # Search/UI identity risk is evaluated over the entire canonical directory,
    # not the first 12 suggestions; don't silently choose between two provider
    # IDs just because they share a display name.
    display_ids: dict[str, dict[str, set[str]]] = {}
    for player in _players(artifact):
        if str(player.get("tour") or "").lower() != tour:
            continue
        display_key = comparator_name_key(player.get("name"))
        player_id = str(player.get("player_id") or "")
        if display_key and player_id:
            buckets = display_ids.setdefault(display_key, {"provider": set(), "history": set()})
            buckets["history" if player_id.startswith("hist-js:") else "provider"].add(player_id)
        complete_key = _full_name_key(player.get("name"))
        if complete_key:
            full_names.setdefault(complete_key, []).append(player)
            # Only replace historical *display* records with a unique
            # canonical full spelling, never between different provider IDs.
            if not str(player.get("player_id") or "").startswith("hist-js:"):
                provider_names.setdefault(comparator_name_key(player.get("name")), []).append(player)
        names = [str(player.get("name") or "")] + [
            str(value) for value in (player.get("aliases") or []) if value
        ]
        normalized = [comparator_name_key(value) for value in names]
        if not any(key in value or (
            initials is not None and value.startswith(initials[0])
            and len(value.split(" ", 1)[0]) > 1 and value.endswith(f" {initials[1]}")
        ) for value in normalized):
            continue
        exact = any(value == key for value in normalized)
        prefix = any(value.startswith(key) for value in normalized)
        ranked.append((
            not exact,
            not prefix,
            -int(player.get("matches_seen") or 0),
            str(player.get("name") or "").casefold(),
            player,
        ))
    ranked.sort(key=lambda row: row[:-1])
    visible = []
    seen_ids: set[str] = set()
    seen_names: set[str] = set()
    for candidate in ranked:
        player = candidate[-1]
        if str(player.get("player_id") or "").startswith("hist-js:") and _full_name_key(player.get("name")):
            preferred = provider_names.get(comparator_name_key(player.get("name")), [])
            if len(preferred) == 1:
                player = preferred[0]
        short_key = _abbreviated_name_key(player.get("name"))
        if short_key:
            full = _safe_abbreviation_target(player, full_names.get(short_key, []))
            if full is not None:
                player = full
        player_id = str(player.get("player_id") or "")
        display_key = comparator_name_key(player.get("name"))
        if not player_id or player_id in seen_ids or display_key in seen_names:
            continue
        seen_ids.add(player_id)
        seen_names.add(display_key)
        ids = display_ids.get(display_key) or {"provider": set(), "history": set()}
        # Provider + historical fragment may be shown as one provider entry;
        # two provider IDs (or two unlinked history-only IDs) must not become
        # one selectable, invented identity.
        ambiguous = len(ids["provider"]) > 1 or (
            not ids["provider"] and len(ids["history"]) > 1
        )
        visible.append({
            "player_id": player_id,
            "ambiguous_identity": ambiguous,
            "name": str(player.get("name") or ""),
            # An alias is only display/search evidence, NOT an ID merge.
            "aliases": [str(value)[:120] for value in (player.get("aliases") or [])[:12] if value],
            "tour": tour,
            "rank": player.get("rank"),
            "matches_seen": int(player.get("matches_seen") or 0),
        })
        if len(visible) >= max(1, min(int(limit), 25)):
            break
    return visible


def _resolve(artifact: Mapping, value: str, *, tour: str) -> dict:
    raw = str(value or "").strip()
    key = comparator_name_key(raw)
    matches = []
    for player in _players(artifact):
        if str(player.get("tour") or "").lower() != tour:
            continue
        # Search results submit canonical IDs. Direct typed names remain
        # supported, but never with fuzzy identity promotion.
        if raw and str(player.get("player_id") or "") == raw:
            return player
        names = [str(player.get("name") or "")] + [
            str(alias) for alias in (player.get("aliases") or []) if alias
        ]
        if key and any(comparator_name_key(name) == key for name in names):
            matches.append(player)
    unique = {str(row.get("player_id") or ""): row for row in matches}
    unique.pop("", None)
    if not unique:
        raise RuntimePlayerNotFound(f"player not found: {value}")
    if len(unique) != 1:
        raise RuntimeAmbiguousPlayer(f"ambiguous player: {value}")
    return next(iter(unique.values()))


def _artifact_freshness(artifact: Mapping, now: datetime) -> dict:
    generated = _parse_time(artifact.get("generated_at"))
    cutoff = _parse_time(artifact.get("cutoff_utc"))
    age_hours = max((now - generated).total_seconds() / 3600.0, 0.0)
    if age_hours > 36.0:
        raise RuntimeArtifactStale("comparator artifact older than 36 hours")
    return {
        "generated_at": generated.isoformat(),
        "cutoff_utc": cutoff.isoformat(),
        "age_hours": round(age_hours, 2),
        "stale": age_hours > 24.0,
        "cutoff_age_hours": round(max(0.0, (now - cutoff).total_seconds() / 3600.0), 2),
        "latest_canonical_completed_match_utc": (artifact.get("source") or {}).get("latest_canonical_completed_match_utc"),
        "latest_market_stat_match_by_tour": (artifact.get("source") or {}).get("latest_market_stat_match_by_tour") or {},
    }


def _quality(builder: FeatureBuilder, match: MatchRecord) -> dict:
    p1 = builder._state(match, True)
    p2 = builder._state(match, False)
    surface = stats_surface_key(match.surface)
    samples = {
        "player1_matches": int(p1.matches),
        "player2_matches": int(p2.matches),
        "player1_surface_matches": int(p1.surface_matches.get(surface, 0)),
        "player2_surface_matches": int(p2.surface_matches.get(surface, 0)),
    }
    minimum = min(samples["player1_matches"], samples["player2_matches"])
    surface_minimum = min(samples["player1_surface_matches"], samples["player2_surface_matches"])
    band = (
        "high" if minimum >= 25 and surface_minimum >= 10
        else "medium" if minimum >= 10 and surface_minimum >= 4
        else "low"
    )
    return {"band": band, **samples}


def _window(rows) -> dict:
    return {
        "matches": len(rows),
        "wins": sum(float(row.won) >= .5 for row in rows),
    }


def _player_stats(builder: FeatureBuilder, match: MatchRecord, *, first: bool, details=None) -> dict:
    state = builder._state(match, first)
    surface = stats_surface_key(match.surface)
    # Feature state has already replayed only matches before the UTC-day
    # cutoff. Preserve that boundary for every explanatory statistic.
    recent_all = [row for row in state.recent if row.played_at < match.scheduled_at]
    recent = recent_all[-10:]
    surface_all = [row for row in recent_all if stats_surface_key(row.surface) == surface]
    surface_recent = surface_all[-10:]
    serve_samples = sum(row.serve_quality is not None for row in surface_all)
    return_samples = sum(row.return_quality is not None for row in surface_all)
    serve = builder._stat_quality(state, match.scheduled_at, "serve_quality", surface=surface) if serve_samples else None
    ret = builder._stat_quality(state, match.scheduled_at, "return_quality", surface=surface) if return_samples else None
    rest = (
        (match.scheduled_at.date() - state.last_played.date()).days
        if state.last_played is not None and state.last_played < match.scheduled_at
        else None
    )
    def fatigue(days):
        if not recent_all:
            return None
        window = [row for row in recent_all
                  if row.played_at >= match.scheduled_at - timedelta(days=days)]
        if len(recent_all) == state.recent.maxlen and recent_all[0] in window:
            return None
        known = [row.sets_played for row in window]
        complete = all(isinstance(value, (float, int)) and math.isfinite(value) and value > 0
                       for value in known)
        return {"matches": len(window), "sets": int(sum(known)) if complete else None}

    def observed_rate(field):
        # Rich-rate inputs are proportions, not arbitrary numerical features.
        # Quarantine malformed historic values rather than allowing one
        # out-of-range sample to distort a player comparison.
        known = []
        for row in surface_all:
            try:
                value = float(getattr(row, field, None))
            except (TypeError, ValueError, OverflowError):
                continue
            if math.isfinite(value) and 0.0 <= value <= 1.0:
                known.append(value)
        return {"mean": round(sum(known) / len(known), 4) if known else None,
                "matches": len(known), "window": int(state.recent.maxlen or 80)}

    return {
        "last_completed_match_utc": state.last_played.isoformat() if state.last_played else None,
        "history_matches": int(state.matches),
        "surface_matches": int(state.surface_matches.get(surface, 0)),
        "overall_elo": round(float(state.overall_elo), 1),
        "surface_elo": round(float(state.get_surface_elo(surface)), 1),
        "recent_5": _window(recent[-5:]),
        "recent_20": _window(recent_all[-20:]),
        "recent_10": _window(recent),
        "surface_recent_10": _window(surface_recent),
        "surface_recent_20": _window(surface_all[-20:]),
        # Display-only, time ordered and strictly pre-cutoff. Never fed into
        # model features, probabilities or training.
        "surface_recent_results": [
            {
                "result": "W" if float(row.won) >= .5 else "L",
                "played_at": row.played_at.isoformat(),
            }
            for row in surface_all[-20:]
        ],
        "recent_results": [
            {
                "result": "W" if float(row.won) >= .5 else "L",
                "surface": stats_surface_key(row.surface),
                "played_at": row.played_at.isoformat(),
                **(details or {}).get(row.played_at.astimezone(timezone.utc).isoformat(), {}),
            }
            for row in recent
        ],
        "days_since_last_match": rest,
        "fatigue_7d": fatigue(7),
        "fatigue_14d": fatigue(14),
        "surface_serve_quality": None if serve is None else round(float(serve), 4),
        "surface_return_quality": None if ret is None else round(float(ret), 4),
        "surface_quality_samples": {"serve": serve_samples, "return": return_samples},
        "surface_special_rates": {
            "break_point_save": observed_rate("break_point_serve"),
            "break_point_convert": observed_rate("break_point_return"),
            "first_strike": observed_rate("first_strike_serve"),
            "return_in_play": observed_rate("return_in_play"),
        },
        "recent_window_limit": 80,
    }


def _matchup_history(builder: FeatureBuilder, match: MatchRecord) -> dict:
    key1 = builder.player_key(match.tour, match.player1_id)
    key2 = builder.player_key(match.tour, match.player2_id)
    low, high = sorted((key1, key2))
    surface = stats_surface_key(match.surface)

    def orient(value):
        wins = list(value or (0, 0))
        if len(wins) != 2:
            return {"player1_wins": 0, "player2_wins": 0, "matches": 0}
        first, second = (wins[0], wins[1]) if key1 == low else (wins[1], wins[0])
        return {"player1_wins": int(first), "player2_wins": int(second), "matches": int(first + second)}

    return {
        "overall": orient(builder.h2h.get((low, high))),
        "surface": orient(builder.surface_h2h.get((low, high, surface))),
        "scope": "historical_completed_before_utc_day_cutoff",
    }


def compare_from_artifact(
    artifact: Mapping,
    *,
    player1: str,
    player2: str,
    tour: str,
    surface: str,
    best_of: int = 3,
    now: datetime | None = None,
    indoor: bool | None = None,
) -> dict:
    if int(artifact.get("schema") or 0) != 1:
        raise RuntimeComparatorError("unsupported comparator artifact schema")
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    freshness = _artifact_freshness(artifact, now)
    tour = str(tour or "").strip().lower()
    surface = str(surface or "").strip().lower()
    if tour not in ALLOWED_TOURS:
        raise RuntimeComparatorError("tour must be atp or wta")
    if surface not in ALLOWED_SURFACES:
        raise RuntimeComparatorError("unsupported surface")
    hall = surface == "indoor_hard" or indoor is True
    if best_of not in {3, 5} or (tour == "wta" and best_of == 5):
        raise RuntimeComparatorError("unsupported match format")

    left = _resolve(artifact, player1, tour=tour)
    right = _resolve(artifact, player2, tour=tour)
    left_id = str(left.get("player_id") or "")
    right_id = str(right.get("player_id") or "")
    if (left_id == right_id or
            comparator_name_key(left.get("name")) == comparator_name_key(right.get("name"))):
        # Two source IDs with an identical display name are not verified
        # different people. Reject this synthetic self-match before prediction.
        raise RuntimeComparatorError("players must be different")

    builder = FeatureBuilder.from_state(artifact.get("feature_state"))

    def form_details(pid):
        players = artifact["feature_state"]["players"]
        return players.get(builder.player_key(tour, pid), {}).get("form_details", {})

    for player_id in (left_id, right_id):
        if builder.player_key(tour, player_id) not in builder.players:
            raise RuntimePlayerNotFound("player has no point-in-time feature state")

    match = MatchRecord(
        match_id=f"compare:{tour}:{left_id}:{right_id}:{surface}:{best_of}",
        tour=tour,
        scheduled_at=now,
        player1_id=left_id,
        player1_name=str(left.get("name") or player1),
        player2_id=right_id,
        player2_name=str(right.get("name") or player2),
        surface=surface,
        player1_rank=left.get("rank"),
        player2_rank=right.get("rank"),
        best_of=best_of,
        indoor=hall,
        status="upcoming",
    )
    features = builder.snapshot(match)

    atp_state = artifact.get("atp_leaderboards")
    if isinstance(atp_state, dict):
        features.update(ATPLeaderboardPriors.from_state(atp_state).features_for_match(match, current=True))
    atp_rank_state = artifact.get("atp_rank_history")
    if isinstance(atp_rank_state, dict):
        features.update(ATPRankHistory.from_state(atp_rank_state).features_for_match(match))
    wta_rank_state = artifact.get("wta_rank_history")
    if isinstance(wta_rank_state, dict):
        features.update(WTARankHistory.from_state(wta_rank_state).features_for_match(match))
    wta_state = artifact.get("wta_season_stats")
    if isinstance(wta_state, dict):
        features.update(WTASeasonPriors.from_state(wta_state).features_for_match(match, current=True))

    model = artifact.get("model")
    if not isinstance(model, dict):
        raise RuntimeComparatorError("missing portable model")
    model_features = set(model.get("feature_names") or [])
    if model_features & set(ATP_RANK_HISTORY_FEATURE_NAMES) and not isinstance(atp_rank_state, dict):
        raise RuntimeComparatorError("missing ATP rank-history state")
    if model_features & set(WTA_RANK_HISTORY_FEATURE_NAMES) and not isinstance(wta_rank_state, dict):
        raise RuntimeComparatorError("missing WTA rank-history state")
    missing = [name for name in model.get("feature_names") or [] if name not in features]
    if missing:
        raise RuntimeComparatorError("missing model features: " + ", ".join(missing))
    probability = float(predict_probability(model, features))
    if not math.isfinite(probability) or not 0.0 < probability < 1.0:
        raise RuntimeComparatorError("invalid model probability")
    p1, p2 = probability, 1.0 - probability
    winner = left if p1 >= p2 else right

    factor_specs = (
        ("Sila na povrchu", "surface_elo_diff", .12),
        ("Celková výkonnosť", "elo_diff", .12),
        ("Aktuálna forma", "recent_form_diff", .08),
        ("Servis", "serve_quality_diff", .04),
        ("Return", "return_quality_diff", .04),
        ("H2H", "h2h_advantage", .10),
    )
    factors = []
    for label, name, scale in factor_specs:
        value = float(features.get(name, 0.0) or 0.0)
        if abs(value) >= scale:
            factors.append({
                "label": label,
                "advantage_player_id": left_id if value >= 0 else right_id,
                "magnitude": round(abs(value / scale), 3),
            })
    factors.sort(key=lambda row: row["magnitude"], reverse=True)

    quality = _quality(builder, match)
    markets = project_market_state(
        artifact.get("market_state"),
        left_key=builder.player_key(tour, left_id),
        right_key=builder.player_key(tour, right_id),
        tour=tour, surface=stats_surface_key(surface), best_of=best_of,
        now=now, cutoff=_parse_time(freshness["cutoff_utc"]),
    )
    return {
        "schema": 1,
        "generated_at": now.isoformat(),
        "artifact": freshness,
        "model_version": str(model.get("model_version") or ""),
        "api_requests": 0,
        "canonical_read_only": True,
        "tour": tour,
        "surface": surface,
        "best_of": best_of,
        "match_context": {
            "setting": "indoor" if hall else None,
            "court_speed": None, "blinq_probability": None, "odds": None, "selection_id": None,
        },
        "winner": {
            "player_id": str(winner.get("player_id") or ""),
            "name": str(winner.get("name") or ""),
        },
        "confidence": {
            "model_probability": round(max(p1, p2), 6),
            "data_band": quality["band"],
        },
        "player1": {
            "player_id": left_id,
            "name": str(left.get("name") or ""),
            "rank": left.get("rank"),
            "probability": round(p1, 6),
            "fair_odds": round(1.0 / p1, 3),
            "stats": _player_stats(builder, match, first=True, details=form_details(left_id)),
        },
        "player2": {
            "player_id": right_id,
            "name": str(right.get("name") or ""),
            "rank": right.get("rank"),
            "probability": round(p2, 6),
            "fair_odds": round(1.0 / p2, 3),
            "stats": _player_stats(builder, match, first=False, details=form_details(right_id)),
        },
        "quality": quality,
        "markets": markets,
        "factors": factors[:5],
        "h2h": _matchup_history(builder, match),
        "evidence": {
            "history_cutoff_utc": freshness["cutoff_utc"],
            "latest_possible_match_date": (match.scheduled_at.date()).isoformat(),
            "model_unchanged": True,
            "serve_return_quality_is_estimate": True,
            "no_odds_or_external_live_data": True,
            "market_projections_are_not_bookmaker_lines": True,
            "market_projection_samples_required": 6,
        },
    }
