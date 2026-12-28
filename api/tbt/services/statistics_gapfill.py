"""Shared eligibility for the API queue and collector; no provider calls."""
import os
from datetime import datetime, timedelta, timezone
from .cdb_fill_fields import REGISTRY

TARGET_FIELDS = tuple(f"{side}_{field}" for side in ("p1", "p2") for field in
                      ("service_points_won", "return_points_won", "aces", "double_faults"))
AUTO_FIELDS = tuple(key for key, meta in REGISTRY.items()
                    if meta.group != "score" and "_set" not in key)
# Opt-in only: ordinary serve/return and Aces/DF hourly selection is unchanged.
BREAK_POINT_FIELDS = tuple(f"{side}_{field}" for side in ("p1", "p2") for field in
                           ("break_point_serve_win", "break_point_return_win"))

EMPTY_IS_FINAL_AFTER_DAYS = 7
# Whole-match values that a model reads; the other AUTO_FIELDS are archive detail.
MODEL_INPUT_FIELDS = TARGET_FIELDS + BREAK_POINT_FIELDS + tuple(
    f"{side}_{field}" for side in ("p1", "p2") for field in
    ("service_points_total", "return_points_total", "first_serve_win", "second_serve_win"))


def lacks_model_input(match):
    return any((match.stats or {}).get(key) is None for key in MODEL_INPUT_FIELDS)


def missing_fields(match, *, break_points_focus=False):
    fields = BREAK_POINT_FIELDS if break_points_focus else TARGET_FIELDS
    if not break_points_focus and os.getenv("BLINQ_CDB_FILL_AUTO") == "1":
        fields = AUTO_FIELDS
    return [key for key in fields if (match.stats or {}).get(key) is None]


def canonical_statistics_complete(match, *, break_points_focus=False):
    """The selected canonical fill scope has no NULLs left to supplement.

    Zero counts and zero rates are populated. Do not fetch a row merely to
    cross-check/replace populated values; the importer is strictly NULL-only.
    Optional breakpoint work has its own scope, independent of the routine
    serve/return and ace/DF targets.
    """
    return not missing_fields(match, break_points_focus=break_points_focus)


def event_id(match):
    raw = match.provider_payload or {}
    values = [raw.get(k) for k in
              ("_tbt_provider_event_id", "provider_event_id", "event_id", "eventId", "id")]
    identity = raw.get("_tbt_event_identity")
    if isinstance(identity, dict):
        values.append(identity.get("event_id"))
    ids = {str(v) for v in values if v is not None and str(v).isascii()
           and str(v).isdigit() and int(str(v)) > 0}
    # Conflicting identifiers must not select a provider event by precedence.
    return next(iter(ids)) if len(ids) == 1 else None



def identity_quarantined(match):
    """A proven provider/player identity conflict never expires for the same event."""
    raw = match.provider_payload or {}
    eid = event_id(match)
    if not eid:
        return False
    marker = raw.get("_tbt_statistics") or {}
    if (marker.get("event_id") == eid and marker.get("status") == "conflict"
            and marker.get("reason") == "provider_identity_mismatch"):
        return True
    identity, score = raw.get("_tbt_event_identity") or {}, raw.get("_tbt_score") or {}
    pair = {str(identity.get(k) or "") for k in ("home", "away")}
    return (identity.get("event_id") == score.get("event_id") == eid and identity.get("status") == "mismatch"
            and score.get("status") == "identity_mismatch" and score.get("identity_verified") is False
            and len(pair) == 2 and "" not in pair and pair != {str(match.player1_id), str(match.player2_id)})


def recent_score_identity_conflict(match, now=None, *, days=30):
    """Skip a paid detail recheck when canonical score already proved a mismatch.

    Require TWO matching saved markers with exact provider ID and a timestamp,
    plus a still-conflicting player pair. Missing evidence never suppresses a
    legitimate retry. After the cooldown, the provider can be checked again.
    """
    raw = match.provider_payload if isinstance(match.provider_payload, dict) else {}
    identity = raw.get("_tbt_event_identity")
    score = raw.get("_tbt_score")
    eid = event_id(match)
    if (eid is None or not isinstance(identity, dict) or not isinstance(score, dict)
            or identity.get("status") != "mismatch"
            or identity.get("event_id") != eid
            or score.get("status") != "identity_mismatch"
            or score.get("event_id") != eid
            or score.get("identity_verified") is not False):
        return False
    home, away = str(identity.get("home") or ""), str(identity.get("away") or "")
    expected = {str(match.player1_id), str(match.player2_id)}
    if not home or not away or home == away or {home, away} == expected:
        return False
    try:
        checked = datetime.fromisoformat(str(score["fetched_at"]).replace("Z", "+00:00"))
    except (KeyError, TypeError, ValueError):
        return False
    if checked.tzinfo is None:
        return False
    age = (now or datetime.now(timezone.utc)) - checked.astimezone(timezone.utc)
    return 0 <= age.total_seconds() < days * 86400


def retry_due(match, schema, now=None, *, break_points_focus=False):
    now = now or datetime.now(timezone.utc)
    marker = (match.provider_payload or {}).get("_tbt_statistics", {})
    if not isinstance(marker, dict) or marker.get("schema") != schema or marker.get("event_id") != event_id(match):
        return True
    if marker.get("status") == "available" and not missing_fields(match, break_points_focus=break_points_focus):
        return False
    try:
        checked = datetime.fromisoformat(marker["fetched_at"].replace("Z", "+00:00"))
        if checked.tzinfo is None:
            return False
    except (KeyError, TypeError, ValueError, AttributeError):
        return False  # damaged retry metadata must not cause repeated paid calls
    recent = (now - match.scheduled_at).total_seconds() < 30 * 86400
    days = (7 if marker.get("status") == "available" else 1) if recent else 30
    if marker.get("status") == "conflict" or marker.get("reason") == "empty_whole_match_statistics":
        days = 30
    if (marker.get("reason") == "empty_whole_match_statistics"
            and (checked - match.scheduled_at).total_seconds() >= EMPTY_IS_FINAL_AFTER_DAYS * 86400):
        days = 180  # The provider had time to publish and has nothing for this match.
    elif marker.get("reason") == "empty_whole_match_statistics":
        # Asked too early to be a verdict: once more as soon as an empty answer would be final.
        final = match.scheduled_at + timedelta(days=EMPTY_IS_FINAL_AFTER_DAYS)
        return now >= final and (now - checked).total_seconds() >= 86400
    return (now - checked).total_seconds() >= days * 86400
