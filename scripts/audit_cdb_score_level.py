"""Read-only proposals for CDB score orientation and Slam level.

Input: independently pinned canonical JSON rows and independently pinned
manifest of ORIGINAL native TennisApi category-calendar response bytes.
Never call a provider or write CDB. A matching digest verifies integrity,
not archive provenance; a trusted existing independent index is mandatory.
Unsupported evidence is blocked; never reconstruct raw payload from compact
CDB markers. Default stdout is aggregate; --private-details is local only.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import date, datetime, timezone
import hashlib
import json
import math
from pathlib import Path
from urllib.parse import urlsplit
import re

from _bootstrap import ROOT  # noqa: F401
from tbt.errors import ProviderError
from tbt.match_format import explicit_best_of_from_event
from tbt.providers.score import parse_event_score
from tbt.services.tiers import BY_ID, BY_UNIQUE
from recover_native_event_id import _round


def _id(value):
    text = str(value) if type(value) in (str, int) else ""
    # Native IDs are positive integers; normalize zero-padded numeric aliases
    # so another representation cannot evade the duplicate-ID census.
    return str(int(text)) if 0 < len(text) <= 64 and text.isascii() and text.isdecimal() and int(text) > 0 else None


def _event_claims(row):
    """Return all touched native IDs and a conflicting/malformed flag.

    Count parseable aliases BEFORE deciding whether a canonical row itself is
    admissible. A contradictory row must quarantine another clean row using
    any of the same provider IDs, not disappear from the duplicate census.
    """
    aliases = ("_tbt_provider_event_id", "provider_event_id", "event_id", "eventId", "id")
    claims = [row.get(k) for k in aliases if k != "id"]  # row.id may be an internal canonical key
    malformed = False
    ctx = row.get("provider_payload")
    if ctx not in (None, "") and not isinstance(ctx, dict):
        malformed = True
    if isinstance(ctx, dict):
        claims.extend(ctx.get(k) for k in aliases)
        for key in ("_tbt_event_identity", "event"):
            witness = ctx.get(key)
            if witness in (None, ""):
                continue
            if not isinstance(witness, dict):
                malformed = True
                continue
            claims.extend(witness.get(k) for k in aliases)
            marker = witness.get("_tbt_event_identity")
            if marker not in (None, ""):
                if isinstance(marker, dict):
                    claims.extend(marker.get(k) for k in aliases)
                else:
                    malformed = True
    parsed = [_id(value) for value in claims if value not in (None, "")]
    ids = {value for value in parsed if value is not None}
    return ids, malformed or None in parsed or len(ids) > 1


def _event_id(row):
    ids, conflict = _event_claims(row)
    return next(iter(ids)) if not conflict and len(ids) == 1 else None


def _result(status, reason, changes=None):
    return {"status": status, "reason": reason, "changes": changes or {}}


def _blocked(reason):
    return _result("blocked", reason)


def _identity(row, event):
    p1, p2 = _id(row.get("player1_id")), _id(row.get("player2_id"))
    home, away = event.get("homeTeam") or {}, event.get("awayTeam") or {}
    h, a = _id(home.get("id")), _id(away.get("id"))
    ctx = row.get("provider_payload") or {}
    if ((ctx.get("_tbt_event_identity") or {}).get("status") in {"mismatch", "conflict"}
            or (ctx.get("_tbt_score") or {}).get("status") == "identity_mismatch"
            or (ctx.get("_tbt_statistics") or {}).get("reason") == "provider_identity_mismatch"):
        return "quarantined_identity"
    if (str(row.get("tour", "")).lower() not in {"atp", "wta"}
            or row.get("prediction_family") == "doubles" or row.get("is_doubles") or row.get("doubles")
            or home.get("type") not in (1, "1") or away.get("type") not in (1, "1")):
        return "singles_unverified"
    if not _event_id(row) or _event_id(row) != _id(event.get("id")) or not p1 or not p2 or p1 == p2 or {h, a} != {p1, p2}:
        return "event_or_players_mismatch"
    try:
        start = datetime.fromisoformat(str(row["scheduled_at"]).replace("Z", "+00:00"))
        if start.tzinfo is None or type(event.get("startTimestamp")) is not int or start.astimezone(timezone.utc).timestamp() != event["startTimestamp"]:
            return "start_mismatch"
    except (ValueError, KeyError, TypeError, OverflowError):
        return "start_mismatch"
    tournament = event.get("tournament") or {}
    if not _id(row.get("tournament_id")) or _id(row.get("tournament_id")) != _id(tournament.get("id")):
        return "edition_mismatch"
    canonical_tournament = ctx.get("tournament") or {}
    canonical_unique_raw = (canonical_tournament.get("uniqueTournament") or {}).get("id")
    canonical_unique = _id(canonical_unique_raw)
    witness_unique = _id((tournament.get("uniqueTournament") or {}).get("id"))
    if canonical_unique_raw not in (None, "") and (not canonical_unique or canonical_unique != witness_unique):
        return "unique_tournament_mismatch"
    marker = ctx.get("_tbt_event_identity") or {}
    if marker.get("status") not in (None, "", "finished", "completed"):
        return "canonical_identity_status_conflict"
    raw_round = _round((event.get("roundInfo") or {}).get("name"))
    if not raw_round or raw_round != _round(row.get("round_name")):
        return "round_mismatch"
    status = event.get("status") or {}
    termination = " ".join(str(v or "") for v in (status.get("description"), (ctx.get("_tbt_termination") or {}).get("reason"))).lower()
    if (str(row.get("status", "")).lower() not in {"finished", "completed"} or status.get("type") != "finished"
            or any(t in termination for t in ("retir", "walkover", "walk over", "default", "abandon", "cancel", "interrupt", "suspend", "postpon"))):
        return "nonstandard_or_unfinished"
    code = event.get("winnerCode")
    if type(code) is not int or code not in (1, 2) or _id(row.get("winner_id")) != (h if code == 1 else a):
        return "winner_mismatch"
    return None


def _number(value):
    return type(value) in (float, int) and 0 <= value <= 10000 and int(value) == value


FORMAT_ALIASES = ("bestOf", "best_of", "setsToPlay", "sets_to_play")
SUMMARY_ALIASES = ("current", "display", "norm")


def _strict_count(value):
    """Explicit native integer witness; not booleans, coercions or guesses."""
    if type(value) is int:
        return value if value >= 0 else None
    if type(value) is float:
        return int(value) if math.isfinite(value) and value >= 0 and value.is_integer() else None
    if isinstance(value, str):
        token = value.strip()
        if 0 < len(token) <= 64 and re.fullmatch(r"[0-9]+(?:[.]0+)?", token):
            return int(token.split(".", 1)[0])
    return None


def _unanimous_count(values, expected, *, require=False):
    explicit = [v for v in values if v not in (None, "")]
    return (bool(explicit) or not require) and all(_strict_count(v) == expected for v in explicit)


def _format_matches(row, event, best):
    # These are precisely the explicit fields recognized by
    # match_format.explicit_best_of_from_event. Its normalizer selects the
    # first valid value; this correction oracle must admit only unanimity.
    if not _unanimous_count((event.get(key) for key in FORMAT_ALIASES), best, require=True):
        return False
    if explicit_best_of_from_event(event) != best:
        return False
    # Also refuse contradictory explicit canonical/compact format witnesses.
    # A missing optional marker is not a contrary witness.
    ctx = row.get("provider_payload") or {}
    marker = ctx.get("_tbt_match_format")
    score = ctx.get("_tbt_score")
    if marker not in (None, "") and not isinstance(marker, dict):
        return False
    if score not in (None, "") and not isinstance(score, dict):
        return False
    marker, score = marker or {}, score or {}
    if marker.get("status") == "conflict":
        return False
    stored = [scope.get(key) for scope in (row, ctx) for key in FORMAT_ALIASES]
    stored.extend(marker.get(key) for key in ("best_of", "provider_best_of", "score_best_of"))
    stored.append(score.get("best_of"))
    return _unanimous_count(stored, best)


def _score(row, event):
    # parse_event_score accepts wrappers, but this oracle admits only one
    # already-validated native root. Never mix root periods with another
    # nested event's aggregates.
    if "event" in event:
        return _blocked("nested_native_event_unsupported")
    best = row.get("best_of")
    if type(best) is not int or best not in (3, 5) or not _format_matches(row, event, best):
        return _blocked("explicit_format_unverified")
    p1_home = _id(event["homeTeam"]["id"]) == _id(row["player1_id"])
    blocks = (event.get("homeScore") or {}, event.get("awayScore") or {})
    periods = []
    for i in range(1, 6):
        pair = tuple(block.get(f"period{i}") for block in blocks)
        if pair == (None, None):
            continue
        if len(periods) != i - 1 or any(type(v) is not int or not 0 <= v <= 7 for v in pair):
            return _blocked("nonconsecutive_or_unsupported_period")
        periods.append(pair if p1_home else pair[::-1])
    if any(re.fullmatch(r"period(?:[6-9]|[1-9][0-9]+)(?:TieBreak)?", str(k)) and v is not None for block in blocks for k, v in block.items()):
        return _blocked("extra_period")
    try:
        expected = parse_event_score(event, home_is_player1=p1_home, best_of=best)
    except ProviderError:
        return _blocked("invalid_score")
    if not expected or len(periods) > best:
        return _blocked("invalid_score")
    need = best // 2 + 1
    wins = [0, 0]
    for a, b in periods:
        if max(wins) == need:
            return _blocked("play_after_match_completed")
        wins[int(b > a)] += 1
    if max(wins) != need or (wins[0] > wins[1]) != (_id(row["winner_id"]) == _id(row["player1_id"])):
        return _blocked("score_winner_mismatch")
    # The score normalizer checks only the first valid summary alias;
    # all explicitly present aliases must agree with the same root periods.
    home_wins, away_wins = wins if p1_home else wins[::-1]
    for block, count in zip(blocks, (home_wins, away_wins)):
        if not _unanimous_count((block.get(key) for key in SUMMARY_ALIASES), count):
            return _blocked("conflicting_native_score_summary")
    # Independent arithmetic over the same validated oriented periods must
    # agree with every core aggregate returned by the parser.
    game_counts = [sum(pair[side] for pair in periods) for side in (0, 1)]
    aggregate = {"p1_games_won": game_counts[0], "p2_games_won": game_counts[1],
                 "total_games": sum(game_counts), "p1_sets_won": wins[0],
                 "p2_sets_won": wins[1], "total_sets": len(periods)}
    if any(expected.get(key) != value for key, value in aggregate.items()):
        return _blocked("native_period_aggregate_conflict")
    stats = row.get("stats") or {}
    current = []
    for i in range(1, 6):
        values = tuple(stats.get(f"p{side}_set{i}_games") for side in (1, 2))
        if i <= len(periods):
            if not all(_number(v) for v in values):
                return _blocked("incomplete_canonical_sets")
            current.append(values)
        elif values != (None, None):
            return _blocked("extra_canonical_period")
    already_oriented = current == periods
    if not already_oriented and current != [p[::-1] for p in periods]:
        return _blocked("not_exact_full_reversal")
    # No guessing of tie-break points; preserve all non-score fields.
    if not already_oriented and any(stats.get(f"p{s}_set{i}_tiebreak_points") is not None for s in (1, 2) for i in range(1, 6)):
        return _blocked("tiebreak_points_require_separate_witness")
    for i, pair in enumerate(periods, 1):
        for side, v in enumerate(pair, 1):
            expected[f"p{side}_set{i}_games"] = v
    for k in ("total_games", "total_sets", "tiebreak_sets", "straight_sets", "deciding_set"):
        if stats.get(k) is not None and (not _number(stats[k]) or stats[k] != expected[k]):
            return _blocked("aggregate_score_conflict")
    changes = {}
    for suffix in ("sets_won", "games_won", "first_set_won", "second_set_won", *(f"set{i}_games" for i in range(1, len(periods) + 1))):
        keys = tuple(f"p{s}_{suffix}" for s in (1, 2))
        old = tuple(stats.get(k) for k in keys)
        new = tuple(expected[k] for k in keys)
        if old == (None, None):
            continue
        if not all(_number(v) for v in old) or old not in ((new,) if already_oriented else (new, new[::-1])):
            return _blocked("paired_score_conflict")
        for k, before, after in zip(keys, old, new):
            if before != after:
                changes[k] = {"before": before, "after": after}
    if already_oriented:
        return _result("unchanged", "already_oriented")
    return _result("proposal", "full_set_reversal_verified_against_witness", changes)


SHA = re.compile(r"[a-f0-9]{64}")
NATIVE_HOST = "tennisapi1.p.rapidapi.com"
MAIN_ROUNDS = {"r128", "r64", "r32", "r16", "qf", "sf", "f"}

def _unique_pairs(pairs):
    out={}
    for k,v in pairs:
        if k in out:
            raise ValueError("ambiguous duplicate JSON key")
        out[k]=v
    return out

def _read(path, sha):
    raw = Path(path).read_bytes()
    if not isinstance(sha, str) or not SHA.fullmatch(sha) or hashlib.sha256(raw).hexdigest() != sha:
        raise ValueError("unverified immutable bytes")
    return json.loads(raw, object_pairs_hook=_unique_pairs)

def _sha(obj):
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode()).hexdigest()

def _no_internal(obj):
    if isinstance(obj, dict):
        return all(not str(k).startswith("_tbt_") and _no_internal(v) for k,v in obj.items())
    if isinstance(obj, list):
        return all(_no_internal(x) for x in obj)
    return True

def _date(value):
    return datetime.fromtimestamp(value, tz=timezone.utc).date().isoformat() if type(value) is int else None

def _blocked_scopes(reason):
    return {"score_only":_blocked(reason), "level":_blocked(reason),
            "all_stat_swap":_blocked("not_in_scope")}

def _agree_ids(*values):
    ids=[_id(v) for v in values if v not in (None,"")]
    return ids[0] if ids and all(i and i==ids[0] for i in ids) else None


def _optional_ids(expected, *values):
    return not any(v not in (None,"") for v in values) or (expected is not None and _agree_ids(expected,*values)==expected)


def _native_aliases(row,event):
    """No root/nested metadata alias may contradict the native event witness."""
    ctx=row.get("provider_payload") or {}
    # Nested event wrappers are not a supported compact canonical source;
    # all their ID claims were nevertheless counted in the audit census.
    if ctx.get("event") not in (None, ""):
        return False
    tournament=event.get("tournament") or {}
    edition=_id(tournament.get("id"))
    if not edition or not _optional_ids(edition,tournament.get("tournamentId"),event.get("tournamentId"),event.get("tournament_id")):
        return False
    ct=ctx.get("tournament") or {}
    if not _optional_ids(edition,ct.get("id"),ctx.get("tournamentId"),ctx.get("tournament_id")):
        return False
    unique=_id((tournament.get("uniqueTournament") or {}).get("id"))
    if not _optional_ids(unique,tournament.get("uniqueTournamentId"),event.get("uniqueTournamentId"),event.get("unique_tournament_id")):
        return False
    # Explicit malformed canonical unique aliases are not absence.
    # The canonical nested unique ID is also independently checked in _identity.
    if not _optional_ids(unique,ct.get("uniqueTournamentId"),ctx.get("uniqueTournamentId"),ctx.get("unique_tournament_id")):
        return False
    season=(event.get("season") or {}).get("id")
    season_aliases=(season,event.get("seasonId"),event.get("seasonid"),event.get("season_id"))
    native_season=_agree_ids(*season_aliases)
    if any(v not in (None,"") for v in season_aliases) and not native_season:
        return False
    if not _optional_ids(native_season,(ctx.get("season") or {}).get("id"),ctx.get("seasonId"),ctx.get("seasonid"),ctx.get("season_id"),row.get("season_id"),row.get("seasonId")):
        return False
    home,away=event.get("homeTeam") or {},event.get("awayTeam") or {}
    h,a=_id(home.get("id")),_id(away.get("id"))
    if not h or not a or h==a or not _optional_ids(h,event.get("homeTeamId"),event.get("home_team_id")) or not _optional_ids(a,event.get("awayTeamId"),event.get("away_team_id")):
        return False
    marker=ctx.get("_tbt_event_identity") or {}
    ch,ca=ctx.get("homeTeam") or {},ctx.get("awayTeam") or {}
    if (not _optional_ids(h,marker.get("home"),marker.get("home_id"),marker.get("homeTeamId"),
                          ch.get("id"),ctx.get("homeTeamId"),ctx.get("home_team_id"),ctx.get("home_id"))
            or not _optional_ids(a,marker.get("away"),marker.get("away_id"),marker.get("awayTeamId"),
                                ca.get("id"),ctx.get("awayTeamId"),ctx.get("away_team_id"),ctx.get("away_id"))
            or any(team.get("type") not in (None,"",1,"1") for team in (ch,ca))):
        return False
    code=event.get("winnerCode")
    if type(code) is not int or code not in (1,2):
        return False
    winner=h if code==1 else a
    if not _optional_ids(winner,event.get("winnerId"),event.get("winner_id"),event.get("winnerTeamId"),event.get("winner_team_id"),(event.get("winner") or {}).get("id"),ctx.get("winnerId"),ctx.get("winner_id")):
        return False
    start=event.get("startTimestamp")
    if type(start) is not int:
        return False
    when=datetime.fromtimestamp(start,tz=timezone.utc)
    for value in (event.get("scheduledAt"),event.get("scheduled_at"),event.get("startTime"),row.get("date")):
        if value in (None,""):
            continue
        if type(value) is int:
            other=datetime.fromtimestamp(value,tz=timezone.utc)
        else:
            other=datetime.fromisoformat(str(value).replace("Z","+00:00"))
        if other.tzinfo is None or other.astimezone(timezone.utc)!=when:
            return False
    native_round=_round((event.get("roundInfo") or {}).get("name"))
    if not native_round or any(_round(v)!=native_round for v in (event.get("roundName"),event.get("round_name")) if v not in (None,"")):
        return False
    return True


def load_witnesses(manifest_path, manifest_sha256):
    path = Path(manifest_path).resolve()
    entries = _read(path, manifest_sha256)
    if not isinstance(entries, list):
        raise ValueError("expected independent archive receipt list")
    by_id = defaultdict(list)
    used = set()
    for entry in entries:
        fields = {"path", "sha256", "retrieval_url", "provider", "source_kind", "category_id", "utc_day"}
        if not isinstance(entry, dict) or set(entry) != fields:
            raise ValueError("missing or unexpected receipt fields")
        if entry["provider"] != "tennisapi1" or entry["source_kind"] != "original_calendar_response":
            raise ValueError("archive source must be original independent native calendar")
        url = urlsplit(entry["retrieval_url"])
        if type(entry["category_id"]) is not int or entry["category_id"] not in (-100,3,6):
            raise ValueError("unsupported explicit native category")
        day=date.fromisoformat(entry["utc_day"])
        if day.isoformat() != entry["utc_day"]:
            raise ValueError("invalid receipt UTC day")
        # Existing category_events route uses non-zero-padded provider day token.
        expected=f"/api/tennis/category/{entry['category_id']}/events/{day.day}/{day.month}/{day.year}"
        if url.scheme != "https" or url.netloc != NATIVE_HOST or url.path != expected or url.fragment or url.query:
            raise ValueError("receipt source URL does not bind native category and date")
        archive = (path.parent / entry["path"]).resolve()
        if path.parent not in archive.parents or archive in used:
            raise ValueError("unsafe or duplicate source path")
        used.add(archive)
        payload = _read(archive, entry["sha256"])
        if not isinstance(payload, dict) or not isinstance(payload.get("events"), list) or not _no_internal(payload):
            raise ValueError("not original raw native calendar body")
        for event in payload["events"]:
            if not isinstance(event, dict) or "event" in event or not _id(event.get("id")):
                raise ValueError("invalid or nested native event in raw source")
            if _agree_ids(event.get("id"),event.get("eventId"),event.get("event_id")) != _id(event.get("id")):
                # Any contradictory occurrence blocks the input, rather than
                # filtering it out and falsely admitting a clean duplicate.
                raise ValueError("conflicting native event ID aliases")
            if _date(event.get("startTimestamp")) != entry["utc_day"]:
                raise ValueError("calendar event outside pinned UTC day")
            by_id[_id(event["id"])].append({"event":event, "archive_sha256":entry["sha256"],
                "event_sha256":_sha(event), "source_category_id":entry["category_id"],
                "utc_day":entry["utc_day"], "source_receipt_sha256":_sha(entry)})
    return by_id

def _category_ok(row, event, receipt):
    # Source category metadata belongs to the independently pinned archive
    # manifest, not to an event-level compact marker. The raw tournament
    # category must additionally be present and not contradict the tour.
    wanted={"atp":3, "wta":6}.get(str(row.get("tour","")).lower())
    if wanted is None or receipt["source_category_id"] not in (wanted,-100):
        return False
    tournament=event.get("tournament") or {}
    category=(tournament.get("category") or {}).get("id")
    unique_category=((tournament.get("uniqueTournament") or {}).get("category") or {}).get("id")
    if type(category) is not int or category not in (wanted,-100):
        return False
    for alias in (tournament.get("categoryId"), event.get("categoryId"), event.get("category_id"),
                  (event.get("category") or {}).get("id")):
        if alias not in (None,"") and str(alias)!=str(category):
            return False
    if unique_category is not None and (type(unique_category) is not int or unique_category not in (wanted,-100)):
        return False
    # Generic-tour calendars cannot be used with a contradictory Slam category.
    if receipt["source_category_id"] != -100 and (category == -100 or unique_category == -100):
        return False
    ctx=row.get("provider_payload") or {}
    old=ctx.get("_tbt_source_category_id")
    if old not in (None,"") and str(old) not in {str(wanted),"-100"}:
        return False
    canonical_tournament=ctx.get("tournament") or {}
    for value in ((canonical_tournament.get("category") or {}).get("id"),canonical_tournament.get("categoryId"),
                  ctx.get("categoryId"),ctx.get("category_id"),(ctx.get("category") or {}).get("id")):
        if value not in (None,"") and (type(value) not in (int,str) or str(value)!=str(category)):
            return False
    return True

def _level(row,event,receipt,score):
    if score["status"]=="blocked":
        return _blocked("score_evidence_unverified")
    tournament=event["tournament"]
    mapped=BY_ID.get(_id(tournament.get("id")))
    unique=BY_UNIQUE.get(_id((tournament.get("uniqueTournament") or {}).get("id")))
    wanted=f"{row['tour'].upper()} Grand Slam"
    # tiers.py EDITIONS is explicitly 2026-only; older/unlisted editions HOLD.
    if receipt["source_category_id"] != -100 or receipt["utc_day"][:4]!="2026" or mapped!=wanted or unique!=wanted:
        return _blocked("native_slam_exact_edition_unverified")
    if _round(row.get("round_name")) not in MAIN_ROUNDS:
        return _blocked("main_draw_round_unverified")
    if row.get("best_of") != (5 if wanted.startswith("ATP") else 3):
        return _blocked("slam_main_draw_format_conflict")
    old=row.get("tournament_level")
    token=str(old or "").strip().casefold()
    if token in {wanted.casefold(),"grand slam"}:
        return _result("unchanged","slam_already_classified")
    if token not in {"",str(row["tour"]).casefold()}:
        return _blocked("contradictory_explicit_canonical_level")
    return _result("proposal","native_slam_exact_category_and_2026_edition",{"tournament_level":{"before":old,"after":wanted}})

def _propose_verified_receipt(row, receipt):
    try:
        # Receipt produced by load_witnesses; check shape/integrity again.
        if set(receipt)!={"event","archive_sha256","event_sha256","source_category_id","utc_day","source_receipt_sha256"}:
            return _blocked_scopes("invalid_source_receipt")
        if not all(SHA.fullmatch(receipt[k]) for k in ("archive_sha256","event_sha256","source_receipt_sha256")):
            return _blocked_scopes("invalid_source_receipt")
        event=receipt["event"]
        if not _no_internal(event) or _sha(event)!=receipt["event_sha256"] or _date(event["startTimestamp"])!=receipt["utc_day"]:
            return _blocked_scopes("stale_or_modified_native_event")
        ctx=row.get("provider_payload") or {}
        # A bare generic event ID must not relink another provider's namespace.
        if _id(ctx.get("_tbt_provider_event_id")) != _id(event.get("id")):
            return _blocked_scopes("unbound_native_identity")
        if not _category_ok(row,event,receipt):
            return _blocked_scopes("native_category_or_tour_conflict")
        if not _native_aliases(row,event):
            return _blocked_scopes("conflicting_native_identity_aliases")
        reason=_identity(row,event)
        if reason:
            return _blocked_scopes(reason)
        score=_score(row,event)
        if score["status"]=="proposal":
            # Never include non-score data or an all-stat swap, even if a future
            # revision of the underlying oracle changes its output.
            allowed=re.compile(r"p[12]_(?:sets_won|games_won|first_set_won|second_set_won|set[1-5]_games)")
            if not score["changes"] or any(not allowed.fullmatch(k) for k in score["changes"]):
                return _blocked_scopes("unexpected_non_score_change")
        return {"score_only":score, "level":_level(row,event,receipt,score),
                "all_stat_swap":_blocked("not_in_scope")}
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
        return _blocked_scopes("malformed_or_unverified_receipt")

def propose_score_correction(row, manifest_path, manifest_sha256):
    """Single-row diagnostic; trust only the independently SHA-pinned raw manifest."""
    witnesses=load_witnesses(manifest_path, manifest_sha256)
    event_id=_event_id(row)
    if not event_id or len(witnesses[event_id])!=1:
        return _blocked_scopes("missing_or_ambiguous_identity")
    return _propose_verified_receipt(row,witnesses[event_id][0])

def audit(candidates_path, candidates_sha256, manifest_path, manifest_sha256, *, details=False):
    rows=_read(candidates_path,candidates_sha256)
    if not isinstance(rows,list) or not all(isinstance(r,dict) for r in rows):
        raise ValueError("expected canonical row list")
    by_id=load_witnesses(manifest_path,manifest_sha256)
    native=Counter()
    conflicted=set()
    for row in rows:
        claimed, conflict = _event_claims(row)
        native.update(claimed)
        if conflict:
            conflicted.update(claimed)
    canonical=Counter(str(r.get("match_id") or "") for r in rows)
    scopes=("score_only","level","all_stat_swap")
    counts={s:Counter() for s in scopes}
    results=[]
    for row in rows:
        event_id=_event_id(row); mid=str(row.get("match_id") or "")
        receipt=None
        if not mid or canonical[mid]!=1 or not event_id or event_id in conflicted or native[event_id]!=1 or len(by_id[event_id])!=1:
            result=_blocked_scopes("missing_or_ambiguous_identity")
        else:
            receipt=by_id[event_id][0]
            result=_propose_verified_receipt(row,receipt)
        for scope in scopes:
            item=result[scope]; counts[scope][f"{item['status']}:{item['reason']}"]+=1
        if details:
            results.append({"match_id":mid,"canonical_sha256":_sha(row),
              "archive_sha256":receipt["archive_sha256"] if receipt else None,
              "native_event_sha256":receipt["event_sha256"] if receipt else None,
              "source_receipt_sha256":receipt["source_receipt_sha256"] if receipt else None,**result})
    return {"dry_run":True,"production_mutated":False,"rows":len(rows),
      "candidate_sha256":candidates_sha256,"manifest_sha256":manifest_sha256,
      "counts":{k:dict(v) for k,v in counts.items()}, **({"private_details":results} if details else {})}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("candidates", "manifest"):
        parser.add_argument(f"--{name}", required=True)
        parser.add_argument(f"--{name}-sha256", required=True)
    parser.add_argument("--private-details", action="store_true", help="private local report only; never send to public logs")
    args = parser.parse_args()
    print(json.dumps(audit(args.candidates,args.candidates_sha256,args.manifest,args.manifest_sha256,
                           details=args.private_details),sort_keys=True))


if __name__ == "__main__":
    main()
