"""Read-only proposals for CDB score orientation and Slam level.

Input: two private, independently pinned JSON arrays (canonical storage rows
and archived native TennisApi event objects). Never call a provider or write
CDB. A matching digest verifies integrity, not the provenance of the archive;
operators must pin a trusted existing source. Unsupported evidence is blocked.
Default stdout contains aggregate counts; --private-details adds row proposals.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re

from _bootstrap import ROOT  # noqa: F401
from tbt.errors import ProviderError
from tbt.match_format import explicit_best_of_from_event
from tbt.providers.score import parse_event_score
from tbt.services.tiers import BY_ID, BY_UNIQUE
from recover_native_event_id import _round


def _id(value):
    text = str(value) if type(value) in (str, int) else ""
    return text if text.isascii() and text.isdecimal() and int(text) > 0 else None


def _event_id(row):
    ctx = row.get("provider_payload") or {}
    if not isinstance(ctx, dict):
        return None
    identity = ctx.get("_tbt_event_identity") or {}
    if not isinstance(identity, dict):
        return None
    claims = [ctx.get(key) for key in ("_tbt_provider_event_id", "provider_event_id", "event_id", "eventId", "id")]
    claims.append(identity.get("event_id"))
    native = {_id(v) for v in claims if v not in (None, "")}
    return next(iter(native)) if len(native) == 1 and None not in native else None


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
    canonical_unique = _id((canonical_tournament.get("uniqueTournament") or {}).get("id"))
    witness_unique = _id((tournament.get("uniqueTournament") or {}).get("id"))
    if canonical_unique and canonical_unique != witness_unique:
        return "unique_tournament_mismatch"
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


def _score(row, event):
    best = row.get("best_of")
    if type(best) is not int or best not in (3, 5) or explicit_best_of_from_event(event) != best:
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


def _level(row, event, score_result):
    # Native category alone is shared between ATP and WTA. Require the exact
    # stable Slam ID as well, and do not infer qualifying from the name.
    tournament = event.get("tournament") or {}
    edition = BY_ID.get(_id(tournament.get("id")))
    unique = BY_UNIQUE.get(_id((tournament.get("uniqueTournament") or {}).get("id")))
    wanted = f"{row['tour'].upper()} Grand Slam"
    if str(event.get("_tbt_source_category_id")) != "-100" or unique != wanted or (edition is not None and edition != wanted):
        return _blocked("slam_native_category_or_tier_unverified")
    if _round(row.get("round_name")) not in {"r128", "r64", "r32", "r16", "qf", "sf", "f"}:
        return _blocked("main_draw_round_unverified")
    # Check that the exact same event also has completed score/winner evidence.
    if row.get("best_of") != (5 if wanted.startswith("ATP") else 3):
        return _blocked("slam_main_draw_format_conflict")
    if score_result["status"] == "blocked":
        return _blocked("score_evidence_unverified")
    old = row.get("tournament_level")
    if str(old or "").strip().casefold() in {wanted.casefold(), "grand slam"}:
        return _result("unchanged", "slam_already_classified")
    return _result("proposal", "native_slam_category_and_edition", {"tournament_level": {"before": old, "after": wanted}})


def propose(row, event):
    try:
        reason = _identity(row, event)
        if not reason:
            score = _score(row, event)
            return {"score": score, "level": _level(row, event, score)}
    except (AttributeError, KeyError, TypeError, ValueError, OverflowError):
        reason = "malformed_evidence"
    return {"score": _blocked(reason), "level": _blocked(reason)}


def read_pinned(path, sha):
    content = Path(path).read_bytes()
    if not re.fullmatch(r"[a-f0-9]{64}", sha) or hashlib.sha256(content).hexdigest() != sha:
        raise ValueError("input SHA256 mismatch")
    rows = json.loads(content)
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError("expected a JSON array of records")
    return rows


def audit(rows, witnesses, *, details=False):
    by_id = defaultdict(list)
    for event in witnesses:
        event = event.get("event", event)
        if isinstance(event, dict) and (native := _id(event.get("id"))):
            by_id[native].append(event)
    valid = Counter(_event_id(r) for r in rows)
    counts = {scope: Counter() for scope in ("score", "level")}
    proposals = []
    for row in rows:
        native = _event_id(row)
        if not native or valid[native] != 1 or len(by_id[native]) != 1:
            result = {scope: _blocked("missing_or_ambiguous_identity") for scope in counts}
        else:
            result = propose(row, by_id[native][0])
        for scope, result_item in result.items():
            counts[scope][f"{result_item['status']}:{result_item['reason']}"] += 1
        if details:
            proposals.append({"match_id": row.get("match_id"), "canonical_sha256": hashlib.sha256(json.dumps(row, sort_keys=True, separators=(",", ":")).encode()).hexdigest(), **result})
    return {"dry_run": True, "production_mutated": False, "rows": len(rows), "counts": {s: dict(c) for s, c in counts.items()}, **({"private_details": proposals} if details else {})}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("candidates", "witnesses"):
        parser.add_argument(f"--{name}", required=True)
        parser.add_argument(f"--{name}-sha256", required=True)
    parser.add_argument("--private-details", action="store_true", help="private local report only; never send to public logs")
    args = parser.parse_args()
    rows = read_pinned(args.candidates, args.candidates_sha256)
    events = read_pinned(args.witnesses, args.witnesses_sha256)
    print(json.dumps({**audit(rows, events, details=args.private_details), "candidates_sha256": args.candidates_sha256, "witnesses_sha256": args.witnesses_sha256}, sort_keys=True))


if __name__ == "__main__":
    main()
