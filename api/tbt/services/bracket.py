from __future__ import annotations

from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import math
import re
from zoneinfo import ZoneInfo

from tbt.services.match_status import bracket_fixture_context
from tbt.services.media_storage import _blob_service, _container, _container_name
from tbt.match_format import explicit_best_of_from_event, infer_best_of
from tbt.services.match_status import classify_finished_event, explicit_actual_start, provider_event_schedule
from tbt.utils import clay_hall, event_hall_witnesses, normalize_surface

OFFER_FIELDS = (
    "upcoming", "prime_picks", "top_daily_picks", "daily_picks",
    "value_picks", "doubles_picks", "ace_picks", "sg_picks",
)
BRATISLAVA = ZoneInfo("Europe/Bratislava")


def native_id(value):
    text = str(value or "")
    return text if re.fullmatch(r"[1-9][0-9]{0,17}", text) else ""


def round_key(value):
    return re.sub(r"[^a-z0-9]", "", str(value or "").lower())


def matches_on_day(feed, day):
    for field in OFFER_FIELDS:
        for row in feed.get(field) or []:
            fixture = row.get("fixture") or row
            event_id = native_id(row.get("event_id") or fixture.get("event_id") or fixture.get("match_id") or row.get("id"))
            stamp = fixture.get("scheduled_at") or row.get("scheduled_at") or row.get("start_time")
            if not stamp or not event_id:
                continue
            try:
                moment = datetime.fromisoformat(str(stamp).replace("Z", "+00:00"))
            except ValueError:
                continue
            if moment.tzinfo and moment.astimezone(BRATISLAVA).date() == day:
                yield event_id, fixture


# Keep qualifying and doubles separate from the singles knockout.
KNOCKOUT_ROUNDS = {
    "roundof128": 0, "roundof64": 1, "roundof32": 2, "roundof16": 3,
    "quarterfinal": 4, "quarterfinals": 4,
    "semifinal": 5, "semifinals": 5,
    "final": 6,
}
QUALIFICATION_ROUND_ORDER = {
    "qualificationround1": 1, "qualifyinground1": 1, "qualifying1": 1,
    "qualificationround2": 2, "qualifyinground2": 2, "qualifying2": 2,
    "qualificationround3": 3, "qualifyinground3": 3, "qualifying3": 3,
    "qualificationfinal": 4, "qualifyingfinal": 4, "finalqualifyinground": 4,
}


def tournament_key(event):
    tournament = event.get("tournament") or {}
    unique = tournament.get("uniqueTournament") or {}
    tid = native_id(unique.get("id"))
    sid = native_id((event.get("season") or {}).get("id"))
    return f"{tid}:{sid}" if tid and sid else ""


def draw_team_meta(team):
    country = team.get("country") or {}
    code = country.get("alpha2") if isinstance(country, dict) else None
    rank = team.get("ranking") or team.get("currentRanking")
    meta = {}
    if isinstance(code, str) and len(code) == 2 and code.isascii() and code.isalpha():
        meta["country_code"] = code.upper()
    if type(rank) is int and rank > 0:
        meta["rank"] = rank
    return meta


def observed_match(event):
    event_id = native_id(event.get("id"))
    teams = [event.get(side) or {} for side in ("homeTeam", "awayTeam")]
    if not event_id or any(not native_id(team.get("id")) or not team.get("name") for team in teams):
        return None
    players = [{"id": native_id(team["id"]), "name": str(team["name"])[:120], "score": "", **draw_team_meta(team)} for team in teams]
    if players[0]["id"] == players[1]["id"]:
        return None
    match = {"id": event_id, "parent_id": "", "event_id": event_id, "players": players, "winner_id": ""}
    scheduled = provider_event_schedule(event)
    if scheduled:
        match["scheduled_at"] = scheduled.isoformat()
    winner_code = event.get("winnerCode")
    if (event.get("status") or {}).get("type") == "finished" and type(winner_code) is int and winner_code in (1, 2):
        winner = players[winner_code - 1]["id"]
        apply_settlement(match, {
            "status": "win", "winner_id": winner,
            "provider_home_id": players[0]["id"], "provider_away_id": players[1]["id"],
        }, event)
    tournament = event.get("tournament") or {}
    name = str(tournament.get("name") or "")[:160]
    group_id = native_id(tournament.get("id")) or name.casefold()
    if not group_id:
        return None
    round_name = str((event.get("roundInfo") or {}).get("name") or "")[:80]
    return group_id, name, round_name, match


def observed_draws(matches):
    groups = {}
    for group_id, name, round_name, source in matches.values():
        group_name, rounds = groups.setdefault(group_id, (name, {}))
        key = round_key(round_name)
        stage = KNOCKOUT_ROUNDS.get(key)
        rounds.setdefault((stage, "" if stage is not None else key), {
            "name": round_name, "matches": [],
        })["matches"].append({**source, "parent_id": ""})

    draws = []
    for key, (name, rounds) in groups.items():
        semifinals = rounds.get((5, ""), {}).get("matches", [])
        semifinal_players = {player["id"] for match in semifinals for player in match["players"]}
        if len(semifinals) == 2 and len(semifinal_players) == 4 and (6, "") not in rounds:
            # The two semifinals determine the final even before its fixture ID exists.
            finalists = [
                next((player for player in match["players"] if player["id"] == match["winner_id"]), {})
                for match in semifinals
            ]
            rounds[6, ""] = {"name": "Final", "matches": [{
                "id": "final-slot", "event_id": "", "parent_id": "",
                "players": [{**player, "score": ""} for player in finalists],
                "winner_id": "", "pending_slot": True,
            }]}
            for match in semifinals:
                match["parent_id"] = "final-slot"

        # Qualifying labels are presentation order only, not knockout stages:
        # knowing their order is not evidence of which winners meet next.
        ordered = sorted(rounds, key=lambda slot: (
            slot[0] is not None, slot[0] or 0,
            f"qualification{QUALIFICATION_ROUND_ORDER[slot[1]]}" if slot[1] in QUALIFICATION_ROUND_ORDER else slot[1],
        ))
        for stage, label in ordered:
            if stage is None:
                continue
            following = rounds.get((stage + 1, ""))
            if not following:
                continue
            for match in rounds[stage, label]["matches"]:
                winner = match["winner_id"]
                if not winner:
                    continue
                parents = [parent for parent in following["matches"]
                           if winner in {player.get("id") for player in parent["players"]}]
                if len(parents) == 1:
                    match["parent_id"] = parents[0]["id"]
        draws.append({
            "id": f"observed:{key}", "name": name, "partial": True,
            "rounds": [rounds[slot] for slot in ordered],
        })
    return draws


def normalize_draws(payload):
    if payload and not isinstance(payload.get("cupTrees"), list):
        raise ValueError("Unrecognized cup-trees response")
    draws = []
    for cup in payload.get("cupTrees", []):
        for index, roots in enumerate(cup.get("views") or []):
            rounds = {}

            def walk(node, key, parent_id="", depth=0):
                if not node:
                    return
                if depth > 12:
                    raise ValueError("Unexpected draw depth")
                players = []
                for side in ("leftParticipant", "rightParticipant"):
                    participant = node.get(side) or {}
                    team = participant.get("team") or {}
                    players.append({
                        **draw_team_meta(team),
                        "id": native_id(team.get("id")),
                        "name": str(team.get("name") or "")[:120],
                        "score": str(participant.get("score") if participant.get("score") is not None else "")[:24],
                    })
                winner_id = ""
                if node.get("finished") is True:
                    winners = [player["id"] for side, player in zip(("leftParticipant", "rightParticipant"), players)
                               if (node.get(side) or {}).get("winner") is True and player["id"]]
                    if len(winners) == 1:
                        winner_id = winners[0]
                name = str((node.get("round") or {}).get("description") or "")[:80]
                event_ids = list(dict.fromkeys(filter(None, map(native_id, node.get("eventIds") or []))))
                if name or event_ids or any(player["name"] for player in players):
                    # Multi-event team blocks do not identify a single fixture.
                    rounds.setdefault((depth, name), []).append({
                        "id": key,
                        "parent_id": parent_id,
                        "event_id": event_ids[0] if len(event_ids) == 1 else "",
                        "players": players,
                        "winner_id": winner_id,
                    })
                walk(node.get("left"), f"{key}.1", key, depth + 1)
                walk(node.get("right"), f"{key}.2", key, depth + 1)

            for root_index, root in enumerate(roots):
                walk(root, str(root_index))
            if rounds:
                draws.append({
                    "id": f"{native_id(cup.get('id'))}:{index}",
                    "name": str(cup.get("name") or "")[:160],
                    "rounds": [
                        {"name": name, "matches": matches}
                        for (_, name), matches in sorted(rounds.items(), key=lambda item: -item[0][0])
                    ],
                })
    return draws


def apply_settlement(match, status, event):
    players = match["players"]
    ids = {player["id"] for player in players}
    winner = native_id(status.get("winner_id"))
    home = native_id(status.get("provider_home_id"))
    away = native_id(status.get("provider_away_id"))
    if status.get("status") not in {"win", "loss"} or not winner or len(ids) != 2 or ids != {home, away} or winner not in ids:
        return
    match["winner_id"] = winner
    match["settled_by_worker"] = True
    team_ids = [native_id((event.get(side) or {}).get("id")) for side in ("homeTeam", "awayTeam")]
    if team_ids != [home, away]:
        return
    scores = [event.get(side) or {} for side in ("homeScore", "awayScore")]
    sets = [[score.get(f"period{index}") for score in scores] for index in range(1, 6)]
    appeared = [index for index, pair in enumerate(sets) if any(value is not None for value in pair)]
    if len(appeared) not in {2, 3, 4, 5} or appeared != list(range(len(appeared))):
        return
    complete = sets[:len(appeared)]
    if any(type(a) is not int or type(b) is not int or
           not ((max(a, b) == 6 and 0 <= min(a, b) <= 4) or
                (max(a, b) == 7 and min(a, b) in {5, 6})) for a, b in complete):
        return
    home_wins = sum(a > b for a, b in complete)
    away_wins = len(complete) - home_wins
    if max(home_wins, away_wins) not in {2, 3} or min(home_wins, away_wins) >= max(home_wins, away_wins) or (home_wins > away_wins) != (winner == home):
        return
    for player in players:
        side = 0 if player["id"] == home else 1
        player["score"] = " ".join(str(pair[side]) for pair in complete)


def draw_matches(draws):
    for draw in draws:
        for round_ in draw["rounds"]:
            yield from round_["matches"]


def keep_settlements(draws, previous_draws):
    old = {match["event_id"]: match for match in draw_matches(previous_draws)
           if match.get("settled_by_worker") and match["event_id"]}
    for match in draw_matches(draws):
        previous = old.get(match["event_id"])
        if previous is None:
            continue
        scores = {player["id"]: player["score"] for player in previous["players"]}
        if set(scores) != {player["id"] for player in match["players"]}:
            continue
        match["winner_id"] = previous["winner_id"]
        match["settled_by_worker"] = True
        for player in match["players"]:
            player["score"] = scores[player["id"]] or player["score"]


def build_feed(feed, evidence, previous, day, fetch, limit):
    events = {}
    ambiguous = set()
    for row in evidence.get("events", []):
        event_id = native_id(row.get("id"))
        if not event_id:
            continue
        if event_id in events and events[event_id] != row:
            ambiguous.add(event_id)
        events[event_id] = row
    trusted_events = {eid: event for eid, event in events.items() if eid not in ambiguous}
    statuses = evidence.get("statuses") or {}
    by_tournament = {}
    unresolved = 0
    for event_id, fixture in matches_on_day(feed, day):
        event = events.get(event_id) or fixture.get("provider_payload") or {}
        if native_id(event.get("id")) != event_id:
            unresolved += 1
            continue
        tournament = event.get("tournament") or {}
        unique = tournament.get("uniqueTournament") or {}
        events.setdefault(event_id, event)
        key = tournament_key(event)
        if not key:
            unresolved += 1
            continue
        name = str(unique.get("name") or tournament.get("name") or fixture.get("tournament") or "")[:160]
        _, rounds = by_tournament.setdefault(key, (name, set()))
        key_round = round_key((event.get("roundInfo") or {}).get("name") or fixture.get("round_name"))
        if key_round:
            rounds.add(key_round)

    # Archive only compact prediction records before pruning presentation data.
    # A tournament leaving the current draw must not erase its measured history.
    prediction_history = _sync_prediction_history(previous)
    cutoff = (day - timedelta(days=7)).isoformat()
    entries = {item["id"]: item for item in previous.get("tournaments", []) if item["last_seen"] >= cutoff}
    today = day.isoformat()
    for key, (name, rounds) in by_tournament.items():
        entry = entries.setdefault(key, {"id": key, "name": name, "draws": [], "seen_rounds": []})
        pending = entry.get("pending_rounds", []) if entry.get("last_seen") == today else []
        entry["last_seen"] = today
        entry["pending_rounds"] = sorted(set(pending) | rounds)

    for event_id, event in events.items():
        entry = entries.get(tournament_key(event))
        if not entry or entry["last_seen"] != today:
            continue
        candidate = observed_match(event)
        if not candidate:
            continue
        observed = entry.setdefault("observed_matches", {})
        prior = observed.get(event_id)
        if prior:
            previous_match = prior[3]
            new_match = candidate[3]
            previous_players = {player["id"]: player for player in previous_match["players"]}
            if previous_players.keys() == {player["id"] for player in new_match["players"]}:
                if previous_match["winner_id"] and not new_match["winner_id"]:
                    continue
                if previous_match["winner_id"] == new_match["winner_id"]:
                    for player in new_match["players"]:
                        player["score"] = player["score"] or previous_players[player["id"]]["score"]
        observed[event_id] = candidate

    requests = failures = 0
    active = sorted(
        (entry for entry in entries.values() if entry["last_seen"] == today),
        key=lambda entry: entry.get("last_attempt_at", ""),
    )
    for entry in active:
        rounds = entry.get("pending_rounds", [])
        attempt = [today, rounds]
        previous_attempt = entry.get("attempt") or []
        should_fetch = (
            not entry["draws"] or set(rounds).difference(entry["seen_rounds"])
            or previous_attempt[:1] != [today]
        )
        if not should_fetch or requests >= limit or entry.get("attempt") == attempt:
            continue
        requests += 1
        entry["last_attempt_at"] = datetime.now(BRATISLAVA).isoformat()
        try:
            draws = normalize_draws(fetch(*entry["id"].split(":")) or {})
        except (ValueError, TypeError, AttributeError) as error:
            failures += 1
            print(f"Bracket refresh failed for {entry['id']}: {type(error).__name__}")
        else:
            entry["attempt"] = attempt
            if draws:
                keep_settlements(draws, entry["draws"])
                entry["draws"] = draws
                entry["seen_rounds"] = sorted(set(entry["seen_rounds"]) | set(rounds))

    snapshot = {"schema": 1, "date": day.isoformat(), "tournaments": list(entries.values()),
                "prediction_history": prediction_history,
                "prediction_cursor": str(previous.get("prediction_cursor") or ""),
                "discovery_state": deepcopy(previous.get("discovery_state") or {})}
    _sync_prediction_history(snapshot)
    settle_draws(snapshot, statuses, events)
    verified_at = datetime.now(BRATISLAVA)
    analysis_rows = {}
    for field in OFFER_FIELDS:
        for row in feed.get(field) or []:
            if not isinstance(row, dict):
                continue
            fixture = row.get("fixture") if isinstance(row.get("fixture"), dict) else row
            eid = native_id(row.get("event_id") or fixture.get("event_id") or fixture.get("match_id") or row.get("id"))
            if eid:
                analysis_rows.setdefault(eid, []).append(row)
    for entry in snapshot["tournaments"]:
        matches = [item[3] for item in entry.get("observed_matches", {}).values()]
        matches.extend(draw_matches(entry["draws"]))
        for match in matches:
            event_id = match["event_id"]
            event = trusted_events.get(event_id)
            if event is None and event_id not in ambiguous:
                continue  # retain previously verified context for the same node
            match.pop("analysis_context", None)
            match.pop("current_analysis_context", None)
            if event is not None and tournament_key(event) == entry["id"]:
                teams = {native_id(team.get("id")): team for team in
                         (event.get("homeTeam") or {}, event.get("awayTeam") or {})}
                for player in match["players"]:
                    if player.get("id") and player["id"] in teams:
                        player.update(draw_team_meta(teams[player["id"]]))
                context = bracket_fixture_context(event, match, verified_at)
                if context is not None:
                    match["analysis_context"] = context
                current = _current_analysis_context(
                    analysis_rows.get(event_id, []), event, entry["id"], match, verified_at,
                )
                if current is not None:
                    match["current_analysis_context"] = current
        # Owner 27.11: matches outside the offer inherit tour/surface (and
        # format) only when every verified match of this edition agrees.
        verified = [m["analysis_context"] for m in matches if m.get("analysis_context")
                    and not m["analysis_context"].get("inherited")]
        shared = {}
        for field in ("tour", "surface", "best_of"):
            values = {ctx.get(field) for ctx in verified if ctx.get(field) is not None}
            if len(values) == 1:
                shared[field], = values
        if {"tour", "surface"} <= set(shared):
            for match in matches:
                if (not match.get("analysis_context")
                        and len([p for p in match.get("players", []) if p and p.get("id")]) == 2):
                    match["analysis_context"] = {**shared, "inherited": True,
                                                 "verified_at": verified_at.isoformat()}
    return snapshot, {
        "cup_tree_attempts": requests, "cup_tree_errors": failures, "unresolved_offer_rows": unresolved,
    }


def settle_draws(snapshot, statuses, events):
    for entry in snapshot["tournaments"]:
        matches = [item[3] for item in entry.get("observed_matches", {}).values()]
        matches.extend(draw_matches(entry["draws"]))
        for match in matches:
            event_id = match["event_id"]
            if event_id in statuses:
                apply_settlement(match, statuses[event_id], events.get(event_id, {}))


def load_bracket_snapshot(*, with_revision=False, bind_persistence=True):
    from azure.core.exceptions import ResourceNotFoundError

    with _blob_service() as service:
        blob = service.get_blob_client(_container_name(), "feeds/bracket.json")
        try:
            reader = blob.download_blob()
            snapshot = json.loads(reader.readall())
            if bind_persistence:
                _bind_persistence_receipts(
                    snapshot, getattr(reader.properties, "last_modified", None),
                    getattr(reader.properties, "etag", None),
                )
            return (snapshot, reader.properties.etag) if with_revision else snapshot
        except ResourceNotFoundError:
            return ({}, None) if with_revision else {}


def save_bracket_snapshot(snapshot, *, revision, new_prediction_keys=(), clock=None):
    from azure.core import MatchConditions

    # Preparation freezes the decision in memory. Only this boundary publishes
    # it, and a slow status/archive write must not create a new late comparator
    # contract. Keys supplied by preparation distinguish genuinely new records
    # from previously persisted history with incomplete audit evidence.
    payload = deepcopy(snapshot)
    checked = (clock or (lambda: datetime.now(timezone.utc)))()
    discarded_late = 0
    history = _sync_prediction_history(payload)
    for edition, key in new_prediction_keys:
        records = (history.get(edition) or {}).get("predictions") or {}
        record = records.get(key)
        if not isinstance(record, dict) or record.get("source") != "comparator":
            continue
        scheduled = _instant(record.get("scheduled_at"))
        if not scheduled or not isinstance(checked, datetime) or not checked.tzinfo or checked >= scheduled:
            del records[key]
            discarded_late += 1
    options = ({"overwrite": False} if revision is None else
               {"overwrite": True, "etag": revision, "match_condition": MatchConditions.IfNotModified})
    encoded = json.dumps(payload, ensure_ascii=False, allow_nan=False)
    with _container() as container:
        container.get_blob_client("feeds/bracket.json").upload_blob(
            encoded, **options,
        )
    # The independent reader creates a separate client and reads persisted bytes.
    # A successful upload alone is not evidence that the public snapshot exists.
    persisted = load_bracket_snapshot(bind_persistence=False)
    if persisted != json.loads(encoded):
        raise ValueError("Bracket snapshot read-back mismatch")
    history = persisted.get("prediction_history") or {}
    return {"persisted": True, "readback_verified": True,
            "recorded": sum(len(entry.get("predictions") or {}) for entry in history.values()),
            "editions": sum(bool(entry.get("predictions")) for entry in history.values()),
            "discarded_late": discarded_late}


def _bind_persistence_receipts(snapshot, modified, etag):
    if (not isinstance(snapshot, dict) or not isinstance(modified, datetime)
            or not modified.tzinfo or not isinstance(etag, str) or not etag.strip()):
        return
    # Azure Last-Modified has second precision. Its upper boundary is a
    # conservative proof that these bytes already existed, including when the
    # first independent reader arrives after the match. Never advance a stored
    # per-record receipt when a later snapshot is read or republished.
    modified = modified.astimezone(timezone.utc)
    for edition, archive in _sync_prediction_history(snapshot).items():
        for key, record in archive["predictions"].items():
            if (isinstance(record, dict) and record.get("audit_version") == 2
                    and "first_persisted_at" not in record and "persistence_evidence" not in record
                    and _valid_prediction(record, key, edition)):
                record["first_persisted_at"] = (modified + timedelta(seconds=1)).isoformat()
                record["persistence_evidence"] = {
                    "source": "azure_blob_readback", "blob_last_modified": modified.isoformat(), "etag": etag,
                }


def display_draws(entry):
    observed = entry.get("observed_matches", {})
    if not entry.get("draws"):
        return observed_draws(observed)
    draws = deepcopy(entry["draws"])
    for match in draw_matches(draws):
        candidate = observed.get(match["event_id"])
        if not candidate:
            continue
        fixture = candidate[3]
        known = {player["id"]: player for player in fixture["players"]}
        if known.keys() != {player["id"] for player in match["players"]}:
            continue
        if fixture.get("scheduled_at"):
            match["scheduled_at"] = fixture["scheduled_at"]
        for player in match["players"]:
            source = known[player["id"]]
            player["name"] = player["name"] or source["name"]
            player["score"] = player["score"] or source["score"]
        match["winner_id"] = match["winner_id"] or fixture["winner_id"]
        current = _bound_current_analysis_context(fixture.get("current_analysis_context"), match, entry["id"])
        if current is not None:
            match["current_analysis_context"] = current
    return draws


def _instant(value):
    try:
        value = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return value if value.tzinfo else None
    except ValueError:
        return None


def _pair(match):
    players = match.get("players") or []
    if not isinstance(players, list) or any(not isinstance(player, dict) for player in players):
        return []
    ids = sorted(native_id(p.get("id")) for p in players)
    return ids if len(ids) == 2 and all(ids) and ids[0] != ids[1] else []


_PREDICTION_CORE = (
    "audit_version", "event_id", "edition_id", "player_ids", "predicted_winner_id",
    "probability", "quality", "model_version", "source", "odds", "round",
    "generated_at", "generated_at_basis", "issued_at", "frozen_at", "scheduled_at",
    "artifact", "prematch_evidence",
    "forecast_context",
)


def _record_key(event_id, pair):
    return ":".join((event_id, *pair))


def _set_outcome(record, outcome, reason, *, evidence=None):
    record["outcome"] = outcome
    record["outcome_reason"] = reason
    if evidence is not None:
        record["settlement_evidence"] = evidence
        record["settled_at"] = evidence["checked_at"]


def _merge_records(target, source):
    for key, candidate in source.items():
        if key not in target:
            target[key] = candidate
            continue
        current = target[key]
        if current is candidate or current == candidate:
            continue
        if not isinstance(current, dict) or not isinstance(candidate, dict):
            continue  # Preserve malformed historical evidence; never replace it with a new pick.
        if any(current.get(field) != candidate.get(field) for field in _PREDICTION_CORE):
            _set_outcome(current, "excluded", "conflicting_prediction_record")
            continue
        if current.get("outcome_reason") == "conflicting_prediction_record":
            continue
        receipt_fields = ("first_persisted_at", "persistence_evidence")
        if any(field in current for field in receipt_fields) and any(field in candidate for field in receipt_fields):
            if any(current.get(field) != candidate.get(field) for field in receipt_fields):
                _set_outcome(current, "excluded", "conflicting_prediction_record")
                continue
        elif not any(field in current for field in receipt_fields):
            for field in receipt_fields:
                if field in candidate:
                    current[field] = deepcopy(candidate[field])
        # Only result/confirmation metadata may be reconciled. The prediction
        # itself is immutable, including when active and archived copies meet.
        current_at = _instant(current.get("settled_at"))
        candidate_at = _instant(candidate.get("settled_at"))
        if candidate_at and (current_at is None or candidate_at > current_at):
            for field in ("outcome", "outcome_reason", "settlement_evidence", "settled_at"):
                if field in candidate:
                    current[field] = deepcopy(candidate[field])
        if not current.get("prematch_confirmation") and candidate.get("prematch_confirmation"):
            current["prematch_confirmation"] = deepcopy(candidate["prematch_confirmation"])


def _sync_prediction_history(snapshot):
    history = snapshot.setdefault("prediction_history", {})
    if not isinstance(history, dict):
        raise ValueError("Invalid bracket prediction history")
    for entry in snapshot.get("tournaments", []):
        edition = str(entry.get("id") or "")
        records = entry.get("predictions", {})
        if not isinstance(records, dict):
            raise ValueError("Invalid bracket prediction records")
        if not edition or not records and edition not in history:
            continue
        archive = history.setdefault(edition, {"id": edition, "name": entry.get("name", ""),
                                               "last_seen": entry.get("last_seen", ""), "predictions": {}})
        if not isinstance(archive, dict) or not isinstance(archive.get("predictions"), dict):
            raise ValueError("Invalid bracket prediction archive")
        archive["name"] = str(entry.get("name") or archive.get("name") or "")[:160]
        archive["last_seen"] = max(str(archive.get("last_seen") or ""), str(entry.get("last_seen") or ""))
        _merge_records(archive["predictions"], records)
        entry["predictions"] = archive["predictions"]
    return history


def _entry_records(entry, history=None):
    archive = (history or {}).get(entry.get("id"), {})
    records = archive.get("predictions", {}) if isinstance(archive, dict) else {}
    result = dict(records) if isinstance(records, dict) else {}
    current = entry.get("predictions")
    if isinstance(current, dict):
        # A public read must not mutate the durable archive while merging views.
        result = deepcopy(result)
        _merge_records(result, deepcopy(current))
    return result


def _persistence_instant(record):
    evidence = record.get("persistence_evidence")
    if not isinstance(evidence, dict) or evidence.get("source") != "azure_blob_readback":
        return None
    persisted = _instant(record.get("first_persisted_at"))
    modified = _instant(evidence.get("blob_last_modified"))
    frozen = _instant(record.get("frozen_at"))
    etag = evidence.get("etag")
    if (persisted is None or modified is None or frozen is None
            or not isinstance(etag, str) or not etag.strip()
            or persisted != modified + timedelta(seconds=1) or persisted < frozen):
        return None
    return persisted


def _publication_deadline_missed(record):
    persisted = _persistence_instant(record)
    scheduled = _instant(record.get("scheduled_at"))
    return bool(record.get("audit_version") == 2 and record.get("source") == "comparator"
                and persisted and scheduled and persisted >= scheduled)


def _valid_prediction(record, key, edition):
    if not isinstance(record, dict):
        return False
    event_id = native_id(record.get("event_id"))
    pair = record.get("player_ids")
    if not isinstance(pair, list) or len(pair) != 2 or any(native_id(value) != value for value in pair):
        return False
    if not event_id or pair != sorted(set(pair)) or _record_key(event_id, pair) != key:
        return False
    probability = record.get("probability")
    version = record.get("model_version")
    frozen = _instant(record.get("frozen_at"))
    if (record.get("predicted_winner_id") not in pair
            or type(probability) not in (int, float) or not math.isfinite(probability)
            or not 0 <= probability <= 1 or not isinstance(version, str) or not version.strip()
            or record.get("source") not in {"offer", "comparator"} or frozen is None):
        return False
    if record.get("audit_version") != 2:
        return record.get("audit_version") in (None, 1)
    generated = _instant(record.get("generated_at"))
    scheduled = _instant(record.get("scheduled_at"))
    witness = record.get("prematch_evidence") or {}
    checked = _instant(witness.get("snapshot_checked_at")) if isinstance(witness, dict) else None
    if (record.get("edition_id") != edition or generated is None or scheduled is None
            or not generated <= frozen < scheduled or checked is None or not checked <= frozen < scheduled
            or witness.get("event_id") != event_id or witness.get("edition_id") != edition
            or witness.get("player_ids") != pair or witness.get("status") != "notstarted"
            or _instant(witness.get("scheduled_at")) != scheduled):
        return False
    artifact = record.get("artifact")
    if record.get("source") == "comparator" and artifact is None:
        return False
    if artifact is not None:
        if not isinstance(artifact, dict):
            return False
        produced = _instant(artifact.get("generated_at"))
        cutoff = _instant(artifact.get("cutoff_utc"))
        if produced is None or cutoff is None or not cutoff <= produced <= generated:
            return False
    issued = record.get("issued_at")
    if record.get("source") == "offer" and issued is None:
        return False
    if issued is not None:
        published = _instant(issued)
        if published is None or not generated <= published <= frozen:
            return False
    if ("first_persisted_at" in record or "persistence_evidence" in record) and _persistence_instant(record) is None:
        return False
    return True


def _valid_confirmation(record, edition, checked_at):
    witness = record.get("prematch_confirmation") or {}
    if record.get("audit_version") != 2 or not isinstance(witness, dict):
        return False
    observed = _instant(witness.get("observed_at"))
    capture_started = _instant(witness.get("capture_started_at"))
    scheduled = _instant(witness.get("scheduled_at"))
    frozen = _instant(record.get("frozen_at"))
    persisted = _persistence_instant(record)
    return bool(observed and capture_started and scheduled and frozen and persisted
                and frozen <= persisted < capture_started <= observed < scheduled
                and observed <= checked_at
                and witness.get("event_id") == record.get("event_id")
                and witness.get("edition_id") == edition
                and witness.get("player_ids") == record.get("player_ids")
                and witness.get("status") == "notstarted"
                and witness.get("source") == "fresh_provider_response")


def _effective_outcome(record, key, edition):
    if not _valid_prediction(record, key, edition):
        return "excluded"
    if _publication_deadline_missed(record):
        return "excluded"
    outcome = record.get("outcome")
    if outcome not in {"correct", "incorrect", "pending", "excluded"}:
        return "excluded"
    if record.get("audit_version") != 2 or outcome not in {"correct", "incorrect"}:
        return outcome
    evidence = record.get("settlement_evidence") or {}
    if not isinstance(evidence, dict):
        return "excluded"
    checked = _instant(evidence.get("checked_at"))
    winner = evidence.get("winner_id")
    pair = record["player_ids"]
    if (checked is None or winner not in pair or evidence.get("event_id") != record["event_id"]
            or evidence.get("edition_id") != edition or evidence.get("player_ids") != pair
            or evidence.get("status") not in {"win", "loss"}
            or outcome != ("correct" if winner == record["predicted_winner_id"] else "incorrect")):
        return "excluded"
    actual = _instant(evidence.get("actual_started_at"))
    frozen = _instant(record["frozen_at"])
    persisted = _persistence_instant(record)
    if persisted is None:
        return "excluded"
    if evidence.get("prematch_basis") == "actual_start":
        return outcome if actual and frozen <= persisted < actual <= checked else "excluded"
    if evidence.get("prematch_basis") == "later_notstarted_observation" and actual is None:
        return outcome if _valid_confirmation(record, edition, checked) else "excluded"
    return "excluded"


def prediction_price(record):
    if not isinstance(record, dict):
        return None
    original = record.get("odds") or record.get("historical_odds")
    if original:
        return original
    quote = record.get("prematch_quote") or {}
    captured = _instant(quote.get("captured_at"))
    scheduled = _instant(record.get("scheduled_at"))
    actual = _instant((record.get("settlement_evidence") or {}).get("actual_started_at"))
    if not (captured and scheduled):
        return None
    start = min(scheduled, actual or scheduled)
    # Request time alone is not price evidence: both source side times must be
    # before the start and the acquisition, within the max age. Legacy quotes
    # without source times stay stored but do not price the yield.
    if captured >= start or not _source_window(quote, min(captured, start)):
        return None
    return (quote.get("prices") or {}).get(record.get("predicted_winner_id"))


def prediction_summary(entry, draws, *, records=None):
    records = _entry_records(entry) if records is None else records
    edition = entry["id"]
    outcomes = [_effective_outcome(record, key, edition) for key, record in records.items()]
    profits = []
    for record, outcome in zip(records.values(), outcomes):
        price = prediction_price(record)
        if outcome in ("correct", "incorrect") and type(price) in (float, int) and math.isfinite(price) and price > 1:
            profits.append(price - 1 if outcome == "correct" else -1)
    correct, incorrect = outcomes.count("correct"), outcomes.count("incorrect")
    evaluated = correct + incorrect
    current = {_record_key(eid, pair) for node in draw_matches(draws)
               if not node.get("pending_slot") and (eid := native_id(node.get("event_id")))
               and (pair := _pair(node))}
    times = [_instant(record.get("frozen_at")) for key, record in records.items()
             if _valid_prediction(record, key, edition)]
    return {"correct": correct, "incorrect": incorrect, "evaluated": evaluated,
            "pending": outcomes.count("pending"), "excluded": outcomes.count("excluded"),
            "recorded": len(records), "without_prediction": len(current.difference(records)),
            "rate": correct / evaluated if evaluated else None,
            "yield_units": round(math.fsum(profits), 4) if profits else None, "yield_sample": len(profits),
            "first_frozen_at": min(times).astimezone(timezone.utc).isoformat() if times else None,
            "last_frozen_at": max(times).astimezone(timezone.utc).isoformat() if times else None}


def _comparison_context(event):
    tournament = event.get("tournament") or {}
    unique = tournament.get("uniqueTournament") or {}
    category = tournament.get("category") or unique.get("category") or {}
    name = str(category.get("name") or "").strip().casefold()
    tour = {
        "atp": "atp", "atp challenger": "atp", "challenger men": "atp",
        "wta": "wta", "wta 125": "wta", "wta challenger": "wta",
    }.get(name)
    surface = normalize_surface(event.get("groundType") or event.get("surface")
                                or tournament.get("groundType") or unique.get("groundType"))
    best_of = explicit_best_of_from_event(event)
    if tour and surface in {"hard", "clay", "grass", "indoor_hard"} and best_of in (3, 5):
        return {"tour": tour, "surface": surface, "best_of": best_of,
                **clay_hall(surface, *event_hall_witnesses(event))}
    return None


def _foreign_edition(fixture, edition):
    """True when a feed fixture names another edition, season or tournament. The same rule for the context and the hall."""
    return (fixture.get("edition_id") not in (None, "", edition)
            or fixture.get("season_id") not in (None, "") and native_id(fixture["season_id"]) != edition.split(":")[-1]
            or fixture.get("tournament_logo_id") not in (None, "")
            and native_id(fixture["tournament_logo_id"]) != edition.split(":")[0])


def _with_own_hall(context, event, rows, pair, edition):
    """The hall for the model: only this match's raw event and its own feed rows, never another match of the edition."""
    witnesses, unproven = [*event_hall_witnesses(event)], tournament_key(event) != edition
    for row in rows:
        fixture = row.get("fixture") if isinstance(row.get("fixture"), dict) else row
        ids = sorted(native_id((fixture.get(side) or {}).get("id") or fixture.get(side + "_id")) for side in ("player1", "player2"))
        if ids != pair or _foreign_edition(fixture, edition) or normalize_surface(fixture.get("surface")) != context.get("surface"):
            unproven = True    # a row of this event that does not belong to it, or names another court
        else:
            witnesses += [fixture.get("surface"), fixture.get("indoor") if type(fixture.get("indoor")) is bool else None]
    return {**{key: value for key, value in context.items() if key != "indoor"}, **({} if unproven else clay_hall(context.get("surface"), *witnesses))}


_PREDICTION_PROVIDER_FORMAT_SOURCES = {"provider", "provider_payload", "provider_detail"}
_PREDICTION_INFERRED_FORMAT_SOURCES = {
    "inferred_atp_standard", "inferred_wta_standard", "inferred_itf_standard",
    "inferred_challenger_standard", "inferred_atp_grand_slam_main",
}


def _normalized_prediction_context(rows, event, edition, pair):
    """Reuse a bound canonical fixture for forecasting, not analysis metadata.

    Feed normalization already distinguishes provider facts from conservative
    format inference. Validate that provenance instead of inventing bestOf in
    a partial provider response or weakening the strict analysis contract.
    """
    from tbt.providers.rapidapi import RapidTennisClient

    eid = native_id(event.get("id"))
    event_pair = sorted(native_id((event.get(side) or {}).get("id")) for side in ("homeTeam", "awayTeam"))
    if not eid or tournament_key(event) != edition or event_pair != pair:
        return None, "identity_mismatch"
    if not RapidTennisClient._is_singles_event(event):
        return None, "unsupported_format"
    tournament = event.get("tournament") or {}
    unique = tournament.get("uniqueTournament") or {}
    category = tournament.get("category") or unique.get("category") or {}
    category_id = native_id(category.get("id"))
    live_tour = RapidTennisClient._event_tour(event, int(category_id) if category_id else None)
    live_surface = normalize_surface(event.get("groundType") or event.get("surface")
                                     or tournament.get("groundType") or unique.get("groundType"))
    live_format = explicit_best_of_from_event(event)
    provider_sources = _PREDICTION_PROVIDER_FORMAT_SOURCES
    inferred_sources = _PREDICTION_INFERRED_FORMAT_SOURCES
    contexts, halls = [], [*event_hall_witnesses(event)]
    rejected = "missing_feed_context"
    for row in rows:
        fixture = row.get("fixture") if isinstance(row.get("fixture"), dict) else row
        row_eid = native_id(row.get("event_id") or fixture.get("event_id") or fixture.get("match_id") or row.get("id"))
        ids = sorted(native_id((fixture.get(side) or {}).get("id") or fixture.get(side + "_id"))
                     for side in ("player1", "player2"))
        if row_eid != eid or ids != pair:
            rejected = "feed_identity_mismatch"
            continue
        if _foreign_edition(fixture, edition):
            return None, "feed_edition_mismatch"
        tour = str(fixture.get("tour") or "").strip().casefold()
        surface = normalize_surface(fixture.get("surface"))
        best_of, source = fixture.get("best_of"), str(fixture.get("best_of_source") or "").strip()
        if (tour not in {"atp", "wta"} or surface not in {"hard", "clay", "grass", "indoor_hard"}
                or type(best_of) is not int or best_of not in (3, 5)):
            rejected = "invalid_normalized_context"
            continue
        if source not in provider_sources | inferred_sources:
            rejected = "missing_format_source"
            continue
        # Reject nonstandard/doubles formats even if bestOf was explicitly
        # supplied: the singles comparator is not a team or Fast4 model.
        supported, _ = infer_best_of(
            tour=tour, tournament=" ".join(str(value or "") for value in (
                fixture.get("tournament"), tournament.get("name"), unique.get("name"))),
            tournament_level=" ".join(str(value or "") for value in (fixture.get("competition"), category.get("name"))),
            round_name=str(fixture.get("round") or fixture.get("round_name") or ""),
        )
        if supported is None:
            return None, "unsupported_format"
        if source in inferred_sources:
            normalized, provenance = infer_best_of(
                tour=tour, tournament=fixture.get("tournament"),
                tournament_level=fixture.get("competition") or fixture.get("tournament_level"),
                round_name=fixture.get("round") or fixture.get("round_name"),
            )
            if (normalized, provenance) != (best_of, source):
                return None, "invalid_format_provenance"
            round_info = event.get("roundInfo") if isinstance(event.get("roundInfo"), dict) else {}
            live_round = round_info.get("name") or event.get("round_name")
            live_normalized, _ = infer_best_of(
                tour=live_tour or tour,
                tournament=" ".join(str(value or "") for value in (
                    fixture.get("tournament"), tournament.get("name"), unique.get("name"))),
                tournament_level=" ".join(str(value or "") for value in (
                    fixture.get("competition") or fixture.get("tournament_level"), category.get("name"))),
                round_name=live_round or fixture.get("round") or fixture.get("round_name"),
            )
            # A fresh qualification/main-draw distinction can change a Slam's
            # format. Compare formats rather than round-label spelling.
            if live_normalized != best_of:
                return None, "conflicting_live_context"
        if ((live_tour and live_tour != tour)
                or (live_surface in {"hard", "clay", "grass", "indoor_hard"} and live_surface != surface)
                or (live_format is not None and live_format != best_of)):
            return None, "conflicting_live_context"
        context = {"tour": tour, "surface": surface, "best_of": best_of,
                   "source": "normalized_feed_fixture", "best_of_source": source}
        halls += [fixture.get("surface"), fixture.get("indoor") if type(fixture.get("indoor")) is bool else None]
        if contexts and any(context[key] != contexts[0][key] for key in ("tour", "surface", "best_of")):
            return None, "conflicting_feed_context"
        contexts.append(context)
    if not contexts:
        return None, rejected
    return {**contexts[0], **clay_hall(contexts[0]["surface"], *halls)}, ""


def _prematch_format_source(marker):
    if not isinstance(marker, dict) or type(marker.get("best_of")) is not int or marker["best_of"] not in (3, 5):
        return ""
    source, status = marker.get("source"), marker.get("status")
    if not isinstance(source, str):
        return ""
    if (status == "verified" and source in _PREDICTION_PROVIDER_FORMAT_SOURCES
            or status == "inferred" and source in _PREDICTION_INFERRED_FORMAT_SOURCES):
        return source
    return ""


def _score_has_progress(value):
    """Empty and all-zero provider placeholders do not prove play has begun."""
    if isinstance(value, dict):
        return any(_score_has_progress(item) for item in value.values())
    if isinstance(value, (list, tuple)):
        return any(_score_has_progress(item) for item in value)
    if value is None or value is False:
        return False
    return bool(re.sub(r"[0\s:.,/()\-–—]", "", str(value)))


def _prematch_event_prediction_context(event, edition, pair, scheduled):
    """Normalize already-observed future evidence only when no feed row exists.

    The caller has checked identity, future schedule and worker eligibility.
    Current-analysis metadata is deliberately not an input. Guard raw result
    evidence before normalization, which can clear winners and replace format
    provenance even when called with historical=False.
    """
    from tbt.providers.rapidapi import RapidTennisClient

    if ((event.get("status") or {}).get("type") != "notstarted"
            or any(str(event.get(field) or "").strip().casefold() not in {"", "0"}
                   for field in ("winnerCode", "winner_code", "winnerId", "winner_id", "winnerTeamId"))):
        return None, "result_evidence"
    if any(_score_has_progress(event.get(field)) for field in ("homeScore", "awayScore", "result", "score", "finalScore")):
        return None, "score_evidence"
    if event.get("_tbt_score"):
        return None, "score_provenance"
    raw_marker = event.get("_tbt_match_format")
    if raw_marker and not _prematch_format_source(raw_marker):
        return None, "format_provenance"

    tournament = event.get("tournament") or {}
    unique = tournament.get("uniqueTournament") or {}
    category = tournament.get("category") or unique.get("category") or {}
    category_id = native_id(category.get("id"))
    tour = RapidTennisClient._event_tour(event, int(category_id) if category_id else None)
    if tour not in {"atp", "wta"}:
        return None, "unknown_tour"
    try:
        normalized = RapidTennisClient.normalize_match(deepcopy(event), tour, historical=False)
    except (ValueError, TypeError, AttributeError, OverflowError, OSError):
        return None, "invalid_normalization"
    if normalized.status != "notstarted" or normalized.winner_id is not None:
        return None, "result_evidence"
    if normalized.tour != tour or sorted((normalized.player1_id, normalized.player2_id)) != pair:
        return None, "identity_mismatch"
    if normalized.scheduled_at != scheduled:
        return None, "schedule_mismatch"
    marker = normalized.provider_payload.get("_tbt_match_format")
    source = _prematch_format_source(marker)
    if not source or marker["best_of"] != normalized.best_of:
        return None, "format_provenance"
    if raw_marker and (raw_marker["best_of"] != normalized.best_of
                       or raw_marker["source"] in _PREDICTION_INFERRED_FORMAT_SOURCES and raw_marker["source"] != source):
        return None, "conflicting_format"
    if tour == "wta" and normalized.best_of != 3:
        return None, "unsupported_format"
    fixture = {
        "event_id": native_id(event.get("id")), "edition_id": edition,
        "season_id": edition.split(":")[-1], "tournament_logo_id": edition.split(":")[0],
        "player1_id": normalized.player1_id, "player2_id": normalized.player2_id,
        "tour": normalized.tour, "surface": normalized.surface, "indoor": normalized.indoor,
        "tournament": normalized.tournament, "competition": normalized.tournament_level,
        "round_name": normalized.round_name, "best_of": normalized.best_of, "best_of_source": source,
    }
    context, reason = _normalized_prediction_context([fixture], event, edition, pair)
    if context:
        context["source"] = "normalized_prematch_event"
    return context, reason


_CURRENT_ANALYSIS_FORMAT_SOURCES = {
    "provider", "provider_payload", "provider_detail", "structured_finished_score",
    "inferred_atp_standard", "inferred_wta_standard", "inferred_itf_standard",
    "inferred_challenger_standard", "inferred_atp_grand_slam_main",
}


def _bound_current_analysis_context(context, match, edition):
    """Presentation metadata must still belong to this exact fixture."""
    eid, pair = native_id(match.get("event_id")), _pair(match)
    if (not isinstance(context, dict) or not eid or not pair
            or context.get("event_id") != eid or context.get("edition_id") != edition
            or context.get("player_ids") != pair
            or context.get("tour") not in {"atp", "wta"}
            or context.get("surface") not in {"hard", "clay", "grass", "indoor_hard"}
            or type(context.get("best_of")) is not int or context["best_of"] not in (3, 5)
            or context["tour"] == "wta" and context["best_of"] != 3
            or context.get("source") not in {"normalized_feed_fixture", "normalized_provider_event"}
            or context.get("best_of_source") not in _CURRENT_ANALYSIS_FORMAT_SOURCES):
        return None
    return {**{field: deepcopy(context[field]) for field in (
        "event_id", "edition_id", "player_ids", "tour", "surface", "best_of", "best_of_source", "source",
    )}, **clay_hall(context["surface"], context.get("indoor"))}


def _current_analysis_context(rows, event, edition, match, checked_at):
    """Reuse known fixture facts for today's on-demand comparison only.

    This field is deliberately separate from analysis_context: the forecasting
    worker must never consume a format learned from a finished match's score.
    Both normalizers below are pure helpers over evidence already in memory.
    """
    from tbt.providers.rapidapi import RapidTennisClient

    eid, pair = native_id(event.get("id")), _pair(match)
    event_pair = sorted(native_id((event.get(side) or {}).get("id")) for side in ("homeTeam", "awayTeam"))
    if (not eid or eid != native_id(match.get("event_id")) or not pair or event_pair != pair
            or tournament_key(event) != edition or not RapidTennisClient._is_singles_event(event)):
        return None
    bound_rows = []
    for row in rows:
        fixture = row.get("fixture") if isinstance(row.get("fixture"), dict) else row
        ids = sorted(native_id((fixture.get(side) or {}).get("id") or fixture.get(side + "_id"))
                     for side in ("player1", "player2"))
        if any(ids) and ids != pair:
            return None
        if ids == pair:
            bound_rows.append(row)
    context, reason = _normalized_prediction_context(bound_rows, event, edition, pair)
    if reason in {
        "identity_mismatch", "feed_identity_mismatch", "feed_edition_mismatch", "unsupported_format",
        "invalid_format_provenance", "conflicting_live_context", "conflicting_feed_context",
    }:
        return None

    tournament = event.get("tournament") or {}
    unique = tournament.get("uniqueTournament") or {}
    category = tournament.get("category") or unique.get("category") or {}
    category_id = native_id(category.get("id"))
    tour = RapidTennisClient._event_tour(event, int(category_id) if category_id else None)
    provider_context = None
    if tour in {"atp", "wta"}:
        supported, _ = infer_best_of(
            tour=tour, tournament=" ".join(str(value or "") for value in (
                tournament.get("name"), unique.get("name"))),
            tournament_level=category.get("name"), round_name=(event.get("roundInfo") or {}).get("name"),
        )
        if supported is None:
            return None
        try:
            normalized = RapidTennisClient.normalize_match(event, tour, historical=False)
        except (ValueError, TypeError, AttributeError, OverflowError, OSError):
            normalized = None
        if normalized is not None:
            marker = normalized.provider_payload.get("_tbt_match_format") or {}
            source = marker.get("source")
            if (marker.get("status") == "conflict"
                    or sorted((normalized.player1_id, normalized.player2_id)) != pair):
                return None
            if source == "structured_finished_score":
                terminal = classify_finished_event({
                    "player1": {"id": pair[0]}, "player2": {"id": pair[1]},
                    "winner_id": pair[0], "best_of": normalized.best_of,
                }, event, checked_at=checked_at)
                # A retired BO5 match can stop after two completed sets. Only
                # a normal, identity-bound full result can prove its format.
                if (not terminal or terminal.get("status") not in {"win", "loss"}
                        or not terminal.get("projection_stats")):
                    return None
            if (normalized.surface in {"hard", "clay", "grass", "indoor_hard"}
                    and type(normalized.best_of) is int and normalized.best_of in (3, 5)
                    and (not str(source).startswith("inferred_") or normalized.best_of == supported)
                    and source in _CURRENT_ANALYSIS_FORMAT_SOURCES):
                provider_context = {
                    "tour": tour, "surface": normalized.surface, "best_of": normalized.best_of,
                    "source": "normalized_provider_event", "best_of_source": source,
                    **clay_hall(normalized.surface, normalized.indoor),
                }
    if context and provider_context and any(context[key] != provider_context[key] for key in ("tour", "surface", "best_of")):
        return None
    if context and provider_context:
        # The feed context weighed the event and the feed together; the event alone must not overrule it.
        provider_context = {key: value for key, value in provider_context.items() if key != "indoor"}
        provider_context.update(clay_hall(provider_context["surface"], context.get("indoor")))
    context = provider_context or context
    if context is None:
        return None
    return _bound_current_analysis_context({
        **context, "event_id": eid, "edition_id": edition, "player_ids": pair,
    }, match, edition)


def _offer_prediction(rows, pair):
    candidates = []
    for row in rows:
        source_ids = [native_id((row.get(side) or {}).get("id")) for side in ("player1", "player2")]
        ids = sorted(source_ids)
        winner = native_id(row.get("winner_id") or row.get("selection_id"))
        probability = row.get("blinq_probability")
        version = row.get("model_version")
        raw_quality = row.get("quality") or {}
        raw_quality = raw_quality if isinstance(raw_quality, dict) else {}
        p1, p2 = (raw_quality.get(side) or {} for side in ("player1", "player2"))
        p1, p2 = (value if isinstance(value, dict) else {} for value in (p1, p2))
        if source_ids != pair:
            p1, p2 = p2, p1
        sample_values = [p1.get("matches"), p2.get("matches"),
                         p1.get("surface_matches"), p2.get("surface_matches")]
        quality = {"band": "unknown"}
        if all(type(value) is int and value >= 0 for value in sample_values):
            a, b, sa, sb = sample_values
            band = ("high" if min(a, b) >= 25 and min(sa, sb) >= 10 else
                    "medium" if min(a, b) >= 10 and min(sa, sb) >= 4 else "low")
            quality = dict(band=band, player1_matches=a, player2_matches=b,
                           player1_surface_matches=sa, player2_surface_matches=sb)
        issued = _instant(row.get("issued_at"))
        raw_generated = row.get("generated_at")
        generated = _instant(raw_generated) if raw_generated is not None else issued
        if (ids == pair and winner in pair and type(probability) in (float, int)
                and math.isfinite(probability) and 0 <= probability <= 1
                and isinstance(version, str) and version.strip()
                and issued is not None and generated is not None and generated <= issued):
            raw_odds = row.get("odds")
            odds = raw_odds if type(raw_odds) in (float, int) and math.isfinite(raw_odds) and raw_odds > 1 else None
            candidates.append({"predicted_winner_id": winner, "probability": probability,
                               "quality": quality, "model_version": version,
                               "source": "offer", "odds": odds, "issued_at": issued.isoformat(),
                               "generated_at": generated.isoformat(),
                               "generated_at_basis": "source_timestamp" if raw_generated is not None
                               else "publication_upper_bound"})
    if candidates and all(item == candidates[0] for item in candidates):
        return candidates[0]
    return None


def _confirm_prematch(record, edition, event, events, checked):
    if record.get("audit_version") != 2 or record.get("prematch_confirmation"):
        return
    persisted = _persistence_instant(record)
    if persisted is None:
        return
    observation = getattr(events, "get_observed_at", None)
    observed = observation(record["event_id"]) if callable(observation) else None
    capture_started = getattr(events, "capture_started_at", None)
    scheduled = provider_event_schedule(event)
    frozen = _instant(record["frozen_at"])
    status = event.get("status") or {}
    if (not isinstance(observed, datetime) or not observed.tzinfo
            or not isinstance(capture_started, datetime) or not capture_started.tzinfo or not scheduled
            or not frozen <= persisted < capture_started <= observed < scheduled or observed > checked
            or not isinstance(status, dict) or status.get("type") != "notstarted"
            or _event_has_start(event) or _event_has_winner(event)
            or native_id(event.get("id")) != record["event_id"] or tournament_key(event) != edition
            or sorted(native_id((event.get(side) or {}).get("id")) for side in ("homeTeam", "awayTeam"))
            != record["player_ids"]):
        return
    record["prematch_confirmation"] = {
        "event_id": record["event_id"], "edition_id": edition, "player_ids": list(record["player_ids"]),
        "status": "notstarted", "source": "fresh_provider_response",
        "capture_started_at": capture_started.isoformat(),
        "observed_at": observed.isoformat(), "scheduled_at": scheduled.isoformat(),
    }


def _event_has_winner(event):
    return str(event.get("winnerCode") or "") in {"1", "2"} or any(
        event.get(field) not in (None, "", 0) for field in ("winnerId", "winner_id", "winnerTeamId")
    )


def _event_has_start(event):
    return any(event.get(field) not in (None, "", 0) for field in ("actual_started_at", "actualStartTimestamp"))


def _settle_prediction(record, key, edition, events, statuses, checked):
    if not _valid_prediction(record, key, edition):
        if isinstance(record, dict):
            _set_outcome(record, "excluded", "invalid_prediction_record")
        return
    if record.get("outcome_reason") in {"conflicting_prediction_record", "conflicting_result_evidence",
                                         "participant_change", "late_freeze", "late_publication"}:
        return
    if _publication_deadline_missed(record):
        _set_outcome(record, "excluded", "late_publication")
        return
    eid, pair = record["event_id"], record["player_ids"]
    event = events.get(eid) or {}
    verified = native_id(event.get("id")) == eid and tournament_key(event) == edition
    if event and not verified:
        return
    if verified:
        observed_pair = sorted(native_id((event.get(side) or {}).get("id")) for side in ("homeTeam", "awayTeam"))
        if observed_pair != pair:
            _set_outcome(record, "excluded", "participant_change")
            return
    terminal = statuses.get(eid) or {}
    if verified and (not terminal or not terminal.get("actual_started_at")):
        terminal = classify_finished_event(
            {"player1": {"id": pair[0]}, "player2": {"id": pair[1]}, "winner_id": pair[0]},
            event, checked_at=checked,
        ) or terminal
    if not terminal:
        if verified:
            _confirm_prematch(record, edition, event, events, checked)
        return
    if sorted(native_id(terminal.get(side)) for side in ("provider_home_id", "provider_away_id")) != pair:
        return
    status = terminal.get("status")
    evidence = {"event_id": eid, "edition_id": edition, "player_ids": list(pair),
                "status": status, "checked_at": checked.isoformat()}
    if status in {"retired", "void"}:
        _set_outcome(record, "excluded", status, evidence=evidence)
        return
    winner = native_id(terminal.get("winner_id"))
    if status not in {"win", "loss"} or winner not in pair:
        return
    # An explicit actual start always outranks the alternative notstarted witness.
    raw_start = terminal.get("actual_started_at")
    explicit = explicit_actual_start(event) if verified else None
    if verified and _event_has_start(event) and explicit is None:
        if record.get("outcome") not in {"correct", "incorrect", "excluded"}:
            _set_outcome(record, "pending", "invalid_start_evidence")
        return
    actual = _instant(raw_start)
    frozen = _instant(record["frozen_at"])
    if any(value is not None and value <= frozen for value in (actual, explicit)):
        early_start = min(value for value in (actual, explicit) if value is not None)
        _set_outcome(record, "excluded", "late_freeze", evidence={**evidence, "winner_id": winner,
                                                                 "actual_started_at": early_start.isoformat()})
        return
    if actual is not None and explicit is not None and actual != explicit:
        _set_outcome(record, "excluded", "conflicting_start_evidence")
        return
    if raw_start is None and explicit is not None:
        actual, raw_start = explicit, explicit.isoformat()
    if raw_start is not None and (actual is None or actual > checked):
        if record.get("outcome") not in {"correct", "incorrect", "excluded"}:
            _set_outcome(record, "pending", "invalid_start_evidence")
        return
    if record.get("audit_version") == 2:
        persisted = _persistence_instant(record)
        if persisted is None:
            if record.get("outcome") != "excluded":
                _set_outcome(record, "pending", "awaiting_persistence_evidence")
            return
        if actual is not None and persisted >= actual:
            _set_outcome(record, "excluded", "late_publication", evidence={
                **evidence, "winner_id": winner, "actual_started_at": actual.isoformat(),
            })
            return
    if actual:
        basis = "actual_start"
        evidence["actual_started_at"] = actual.isoformat()
    elif _valid_confirmation(record, edition, checked):
        basis = "later_notstarted_observation"
    else:
        if record.get("outcome") not in {"correct", "incorrect", "excluded"}:
            _set_outcome(record, "pending", "awaiting_start_evidence")
        return
    outcome = "correct" if winner == record["predicted_winner_id"] else "incorrect"
    if record.get("outcome") == outcome and _effective_outcome(record, key, edition) == outcome:
        return
    if (record.get("outcome") in {"correct", "incorrect"}
            and _effective_outcome(record, key, edition) in {"correct", "incorrect"}):
        record["conflicting_result_evidence"] = {**evidence, "winner_id": winner, "prematch_basis": basis}
        _set_outcome(record, "excluded", "conflicting_result_evidence")
        return
    _set_outcome(record, outcome, "confirmed_result", evidence={**evidence, "winner_id": winner, "prematch_basis": basis})


BRACKET_MARKET_PRICE_MAX_AGE = timedelta(hours=6)


def _source_window(quote, cutoff):
    """Both source-reported side times exist, are tz-aware, <= cutoff and <= max age."""
    oldest = _instant((quote or {}).get("odds_price_at"))
    latest = _instant((quote or {}).get("odds_price_latest_at"))
    if not (oldest and latest and cutoff) or oldest > latest:
        return None
    if latest > cutoff or oldest < cutoff - BRACKET_MARKET_PRICE_MAX_AGE:
        return None
    return oldest, latest


def _paired_market(rows, pair, checked):
    """Both player prices from one market observation, never stitched across rows."""
    best = None
    for row in rows:
        fixture = row.get("fixture") or row
        ids = [native_id((fixture.get(side) or {}).get("id")) for side in ("player1", "player2")]
        if sorted(ids) != pair:
            continue
        market = fixture.get("match_winner_market") or row.get("match_winner_market") or {}
        window = _source_window(market, checked)
        prices = {pid: market.get(f"player{i + 1}_odds") for i, pid in enumerate(ids)}
        if window and all(type(p) in (float, int) and math.isfinite(p) and p > 1 for p in prices.values()):
            if best is None or window[1] > best[0][1]:
                best = (window, prices)
    if best is None:
        return None
    (oldest, latest), prices = best
    return {"prices": prices, "odds_price_at": oldest.isoformat(), "odds_price_latest_at": latest.isoformat()}


def _fixture_price(rows, pair, winner, checked):
    quotes = []
    for row in rows:
        fixture = row.get("fixture") or row
        ids = [native_id((fixture.get(side) or {}).get("id")) for side in ("player1", "player2")]
        if sorted(ids) != pair or winner not in ids:
            continue
        for publication in row.get("market_publications") or []:
            if (publication.get("market") == "match_winner"
                    and native_id(publication.get("selection_id")) == winner):
                stamp = _instant(publication.get("issued_at"))
                price = publication.get("odds")
                if stamp and stamp <= checked and type(price) in (float, int) and math.isfinite(price) and price > 1:
                    quotes.append((stamp, price))
        market = fixture.get("match_winner_market") or row.get("match_winner_market") or {}
        # Only a source-reported price time counts; request/capture time is not
        # evidence of when the price was offered. Stale prices are ignored.
        window = _source_window(market, checked)
        price = market.get(f"player{ids.index(winner) + 1}_odds")
        if window and type(price) in (float, int) and math.isfinite(price) and price > 1:
            quotes.append((window[1], price))
    if quotes:
        latest = max(stamp for stamp, _ in quotes)
        prices = {price for stamp, price in quotes if stamp == latest}
        if len(prices) == 1:
            return prices.pop()
    return None


def _freeze_prediction(candidate, selected, frozen, fixtures=(), *, price_cutoff=None):
    entry, key, match, eid, pair, checked, scheduled, context = candidate
    if key in entry["predictions"] or not isinstance(selected, dict) or frozen >= scheduled:
        return
    # A direct callback without its own timestamp was observed completing now.
    # This is not a timestamp inferred from an old provider event payload.
    generated = selected.get("generated_at")
    record = {field: deepcopy(selected[field]) for field in (
        "predicted_winner_id", "probability", "quality", "model_version", "source", "odds", "issued_at", "artifact",
    ) if field in selected}
    if record.get("odds") is None and fixtures:
        price = _fixture_price(fixtures, pair, record.get("predicted_winner_id"), price_cutoff or checked)
        if price is not None:
            record["odds"] = price
    paired = _paired_market(fixtures, pair, price_cutoff or checked) if fixtures else None
    if paired:
        record["player_prices"] = paired["prices"]
    record.update({
        "audit_version": 2, "event_id": eid, "edition_id": entry["id"], "player_ids": pair,
        "round": str(match.get("round_name") or ""),
        "generated_at": generated if generated is not None else frozen.isoformat(),
        "generated_at_basis": selected.get("generated_at_basis") or
        ("source_timestamp" if generated is not None else "inference_completed_at"),
        "frozen_at": frozen.isoformat(), "scheduled_at": scheduled.isoformat(),
        "outcome": "pending", "outcome_reason": "awaiting_result",
        "prematch_evidence": {
            "event_id": eid, "edition_id": entry["id"], "player_ids": list(pair),
            "status": "notstarted", "snapshot_checked_at": checked.isoformat(), "scheduled_at": scheduled.isoformat(),
        },
    })
    if isinstance(context, dict):
        record["forecast_context"] = {field: deepcopy(context[field]) for field in (
            "tour", "surface", "indoor", "best_of", "source", "best_of_source", "inherited",
        ) if field in context}
    if _valid_prediction(record, key, entry["id"]):
        entry["predictions"][key] = record
        return True
    return False


def update_bracket_predictions(snapshot, feed, events, statuses, predict, clock, can_compare, *, diagnostics=None, fetch_prices=None):
    def count(key, amount=1):
        if diagnostics is not None:
            diagnostics[key] = diagnostics.get(key, 0) + amount
    for name in ("unique_matches", "already_recorded", "missing_provider_event", "event_identity_mismatch",
                 "invalid_match_identity", "terminal_or_started", "missing_schedule", "schedule_not_future",
                 "participant_mismatch", "provider_not_notstarted", "eligible", "missing_context",
                 "normalized_context", "normalized_prematch_context", "offer_frozen", "fallback_candidates", "fallback_attempts",
                 "fallback_unavailable", "fallback_invalid", "fallback_frozen", "budget_skipped_candidates"):
        count(name, 0)
    history = _sync_prediction_history(snapshot)
    new_prediction_keys = set()
    # Settle archived editions independently of the current presentation tree.
    # Confirmation runs before new freezes, so the same observation cannot be
    # backdated into proof that a newly generated prediction already existed.
    for edition, archived in history.items():
        for key, record in archived["predictions"].items():
            _settle_prediction(record, key, edition, events, statuses, clock())
    offers, fixtures = {}, {}
    for field in (*OFFER_FIELDS, "results"):
        for row in feed.get(field) or []:
            if not isinstance(row, dict):
                continue
            fixture = row.get("fixture") if isinstance(row.get("fixture"), dict) else row
            eid = native_id(row.get("event_id") or fixture.get("event_id") or fixture.get("match_id") or row.get("id"))
            if eid:
                fixtures.setdefault(eid, []).append(row)
    for archived in history.values():
        for record in archived["predictions"].values():
            if not isinstance(record, dict) or record.get("odds") or record.get("historical_odds"):
                continue
            rows = fixtures.get(record.get("event_id"))
            cutoff = _instant(record.get("frozen_at"))
            if rows and cutoff:
                price = _fixture_price(rows, record.get("player_ids"), record.get("predicted_winner_id"), cutoff)
                if price is not None:
                    record["historical_odds"] = price
    for field in ("top_daily_picks", "daily_picks", "prime_picks", "value_picks"):
        for row in feed.get(field) or []:
            if (str(row.get("market") or "match_winner") == "match_winner"
                    and row.get("publication_status") == "published" and row.get("issued_at")):
                offers.setdefault(native_id(row.get("event_id")), []).append(row)
    def freeze(candidate, selected):
        if not isinstance(selected, dict):
            return False
        eid, pair = candidate[3:5]
        rows = fixtures.get(eid, ())
        checked = clock()
        if (fetch_prices and checked < candidate[6] and not selected.get("odds")
                and _fixture_price(rows, pair, selected.get("predicted_winner_id"), checked) is None):
            fresh = fetch_prices(eid, events[eid])
            if fresh:
                checked = clock()
                rows = [*rows, fresh]
                return _freeze_prediction(candidate, selected, checked, rows, price_cutoff=checked)
        return _freeze_prediction(candidate, selected, clock(), rows)

    fallback, seen, unpriced = {}, set(), []
    for entry in snapshot["tournaments"]:
        records = entry.setdefault("predictions", {})
        for draw in display_draws(entry):
            for round_row in draw["rounds"]:
                for match in round_row["matches"]:
                    eid, pair = native_id(match["event_id"]), _pair(match)
                    if not eid or not pair:
                        count("invalid_match_identity")
                        continue
                    key = _record_key(eid, pair)  # edition scopes the enclosing records
                    if (entry["id"], key) in seen:
                        continue
                    seen.add((entry["id"], key))
                    count("unique_matches")
                    if key in records:
                        record = records[key]
                        scheduled = _instant(record.get("scheduled_at")) if isinstance(record, dict) else None
                        if (scheduled and scheduled > clock() and not match.get("winner_id")
                                and not prediction_price(record) and not statuses.get(eid)
                                and _persistence_instant(record)
                                and _effective_outcome(record, key, entry["id"]) == "pending"):
                            unpriced.append((scheduled, eid, pair, record, entry["id"]))
                        count("already_recorded")
                        continue  # Never regenerate an existing contract, even an invalid one.
                    event = events.get(eid) or {}
                    event_verified = native_id(event.get("id")) == eid and tournament_key(event) == entry["id"]
                    if not event_verified:
                        count("missing_provider_event" if not event else "event_identity_mismatch")
                        continue
                    terminal = statuses.get(eid) or {}
                    if not terminal:
                        terminal = classify_finished_event(
                            {"player1": {"id": pair[0]}, "player2": {"id": pair[1]},
                             "winner_id": pair[0]},
                            event, checked_at=clock(),
                        ) or terminal
                    scheduled = provider_event_schedule(event)
                    event_pair = sorted(native_id((event.get(side) or {}).get("id")) for side in ("homeTeam", "awayTeam"))
                    state = (event.get("status") or {}).get("type")
                    checked = clock()
                    reason = ("terminal_or_started" if terminal or match.get("winner_id") or _event_has_start(event) or _event_has_winner(event)
                              else "missing_schedule" if not scheduled
                              else "schedule_not_future" if scheduled <= checked
                              else "participant_mismatch" if event_pair != pair
                              else "provider_not_notstarted" if state != "notstarted" else "")
                    if reason:
                        count(reason)
                        continue
                    count("eligible")
                    context = match.get("analysis_context") or _comparison_context(event)
                    context_reason = ""
                    if not context:
                        rows = fixtures.get(eid, [])
                        context, context_reason = _normalized_prediction_context(rows, event, entry["id"], pair)
                        if context:
                            count("normalized_context")
                        elif not rows and context_reason == "missing_feed_context":
                            context, context_reason = _prematch_event_prediction_context(event, entry["id"], pair, scheduled)
                            if context:
                                count("normalized_prematch_context")
                            else:
                                context_reason = "prematch_event_" + context_reason
                    if context:
                        context = _with_own_hall(context, event, fixtures.get(eid, ()), pair, entry["id"])
                    candidates = [row for row in offers.get(eid, [])
                                  if (issued := _instant(row["issued_at"])) is not None and issued <= checked]
                    selected = _offer_prediction(candidates, pair)
                    candidate = (entry, key, {"round_name": round_row.get("name")}, eid, pair, checked, scheduled, context)
                    if selected is not None:
                        if freeze(candidate, selected):
                            new_prediction_keys.add((entry["id"], key))
                            count("offer_frozen")
                    elif context:
                        fallback.setdefault(entry["id"] + "/" + key, candidate)
                    else:
                        count("missing_context")
                        count("context_" + (context_reason or "unavailable"))
    # A bounded worker must not retry the same unavailable first four pairs
    # forever. Only a real fallback attempt advances this persisted cursor.
    cursor = str(snapshot.get("prediction_cursor") or "")
    ordered = sorted(fallback)
    count("fallback_candidates", len(ordered))
    start = next((index for index, key in enumerate(ordered) if key > cursor), 0)
    rotated = ordered[start:] + ordered[:start]
    # Give fixtures inside the next hour first use of the bounded inference
    # window. Retain the rotating order within each group for unavailable pairs.
    urgent_until = clock() + timedelta(hours=1)
    rotated.sort(key=lambda key: fallback[key][6] > urgent_until)
    for position, cursor_key in enumerate(rotated):
        if not can_compare():
            count("budget_skipped_candidates", len(ordered) - position)
            break
        candidate = fallback[cursor_key]
        entry, key, _, _, pair, _, scheduled, context = candidate
        if key in entry["predictions"] or clock() >= scheduled:
            continue
        snapshot["prediction_cursor"] = cursor_key
        count("fallback_attempts")
        selected = predict(pair, context)
        if freeze(candidate, selected):
            new_prediction_keys.add((entry["id"], key))
            count("fallback_frozen")
        else:
            count("fallback_unavailable" if selected is None else "fallback_invalid")
    for scheduled, eid, pair, record, edition in sorted(unpriced, key=lambda row: row[:2]):
        checked = clock()
        if checked >= scheduled:
            continue
        rows = fixtures.get(eid, ())
        winner = record["predicted_winner_id"]
        source = "feed"
        if fetch_prices and _fixture_price(rows, pair, winner, checked) is None:
            event = events.get(eid) or {}
            ids = sorted(native_id((event.get(side) or {}).get("id")) for side in ("homeTeam", "awayTeam"))
            if (tournament_key(event) == edition and ids == pair and native_id(event.get("id")) == eid
                    and (event.get("status") or {}).get("type") == "notstarted"
                    and not _event_has_start(event) and not _event_has_winner(event)
                    and provider_event_schedule(event) == scheduled):
                fresh = fetch_prices(eid, event)
                if fresh:
                    checked, rows, source = clock(), [fresh], "tennisapi"
        paired = _paired_market(rows, pair, checked) if checked < scheduled else None
        if paired and paired["prices"].get(winner):
            record["prematch_quote"] = {"captured_at": checked.isoformat(), "odds_source": source, **paired}
            count("existing_predictions_priced")
    _sync_prediction_history(snapshot)
    return new_prediction_keys


# Canonicalize only unambiguous aliases. Qualifying and main draw are not
# interchangeable, and an unknown label never implies a place in the draw.
_ROUND_LABELS = ("Round of 128", "Round of 64", "Round of 32", "Round of 16",
                 "Quarterfinals", "Semifinals", "Final")
_ROUND_ABBREVIATIONS = {"r128": 0, "r64": 1, "r32": 2, "r16": 3,
                        "qf": 4, "sf": 5, "f": 6, "finals": 6}
_QUALIFYING_LABELS = ("Qualification", "Qualification Round 1", "Qualification Round 2",
                      "Qualification Round 3", "Qualification Final")


def _stats_round(record):
    name = record.get("round") if isinstance(record, dict) else None
    label = " ".join(name.split())[:80] if isinstance(name, str) else ""
    if not label:
        return (4, 0, ""), None
    key = round_key(label)
    qualifier = QUALIFICATION_ROUND_ORDER.get(key)
    if qualifier is not None or key in ("qualification", "qualifying"):
        qualifier = qualifier or 0
        return (0, qualifier, ""), _QUALIFYING_LABELS[qualifier]
    stage = KNOCKOUT_ROUNDS.get(key, _ROUND_ABBREVIATIONS.get(key))
    if stage is not None:
        return (2, stage, ""), _ROUND_LABELS[stage]
    if key == "roundrobin":
        return (1, 0, ""), "Round robin"
    return (3, 0, label.casefold()), label


def _round_prediction_stats(records, edition):
    groups = {}
    for key, record in records.items():
        order, label = _stats_round(record)
        counts = groups.setdefault(order, {"label": label, "correct": 0, "incorrect": 0,
                                          "pending": 0, "excluded": 0})
        counts[_effective_outcome(record, key, edition)] += 1
    items = []
    for _, counts in sorted(groups.items()):
        correct = counts["correct"]
        evaluated = correct + counts["incorrect"]
        items.append({"label": counts["label"], "value": f"{correct} z {evaluated}" if evaluated else "—",
                      "hint": "Správne z vyhodnotených" if evaluated else "Zatiaľ bez vyhodnotených predikcií",
                      "counts": {key: counts[key] for key in ("correct", "incorrect", "pending", "excluded")}})
    return items


def tournament_stats(entry, draws, *, records=None):
    records = _entry_records(entry) if records is None else records
    summary = prediction_summary(entry, draws, records=records)
    good, bad = summary["correct"], summary["incorrect"]
    waiting = summary["pending"]
    total = good + bad
    percent = f"{100 * good / total:.1f}".replace(".", ",") + " %" if total else "—"
    return [
        {"id": "accuracy", "title": "Úspešnosť", "items": [
            {"label": "Správne predikcie", "value": percent, "hint": f"{good} z {total} vyhodnotených"},
        ]},
        {"id": "state", "title": "Stav", "items": [
            {"label": label, "value": value, "hint": ""}
            for label, value in (("Správne", good), ("Nesprávne", bad), ("Čaká", waiting))
        ]},
        {"id": "rounds", "title": "Podľa kôl", "round_counts_version": 1,
         "items": _round_prediction_stats(records, entry["id"])},
        {"id": "measurement", "title": "Rozsah merania", "items": [
            {"label": label, "value": value, "hint": hint}
            for label, value, hint in (
                ("Zaznamenané predikcie", summary["recorded"], "Celá edícia turnaja vrátane starších kôl"),
                ("Nezapočítané", summary["excluded"], "Skreč, walkover alebo neúplný či rozporný dôkaz"),
                ("Bez predikcie", summary["without_prediction"], "Aktuálne zápasy bez uloženého záznamu"),
            )
        ]},
    ]


_PUBLIC_PREDICTION_FIELDS = ("event_id", "edition_id", "player_ids", "predicted_winner_id",
                             "probability", "outcome", "outcome_reason")


PUBLIC_FALLBACK_DAYS = 3


def _public_day(snapshot, day):
    """Keep the last verified draw visible until today's collection lands (#2247)."""
    today = day.isoformat()
    seen = {entry.get("last_seen") for entry in snapshot.get("tournaments", []) if entry.get("last_seen")}
    if today in seen:
        return today
    floor = (day - timedelta(days=PUBLIC_FALLBACK_DAYS)).isoformat()
    recent = [value for value in seen if floor <= value < today]
    return max(recent) if recent else today


# Bracket-specific financial fields (#2239): admin-only unless the owner enables
# a level in dashboard.bracket_financials.plans. Stripped from every nesting level.
BRACKET_FINANCIAL_KEYS = frozenset({
    "odds", "player_prices", "odds_kind", "yield_units", "yield_sample", "match_winner_odds",
    "prematch_quote", "historical_odds", "price", "prices", "units", "profit", "yield",
    "priced", "priced_count", "yield_percent",
})


def strip_bracket_financials(value):
    """Return a deep copy with every bracket financial key removed."""
    if isinstance(value, dict):
        return {k: strip_bracket_financials(v) for k, v in value.items() if k not in BRACKET_FINANCIAL_KEYS}
    if isinstance(value, list):
        return [strip_bracket_financials(v) for v in value]
    return value


def admin_brackets(snapshot, day):
    """Admin report: full financial projection plus per-match units (#2239)."""
    payload = public_brackets(snapshot, day, analysis_allowed=True)
    for tournament in payload["tournaments"]:
        for match in draw_matches(tournament["draws"]):
            prediction = match.get("prediction")
            if not prediction:
                continue
            price, outcome = prediction.get("odds"), prediction.get("outcome")
            if outcome in ("correct", "incorrect") and type(price) in (float, int) and price > 1:
                prediction["units"] = round(price - 1, 4) if outcome == "correct" else -1.0
        summary = tournament.get("prediction_summary") or {}
        sample, units = summary.get("yield_sample") or 0, summary.get("yield_units")
        summary["yield_percent"] = round(100 * units / sample, 2) if sample and units is not None else None
    return payload


def public_brackets(snapshot, day, *, analysis_allowed=False):
    today = _public_day(snapshot, day)
    tournaments = []
    for entry in snapshot.get("tournaments", []):
        if entry["last_seen"] != today:
            continue
        draws = display_draws(entry)
        item = {"id": entry["id"], "name": entry["name"], "draws": draws}
        records = _entry_records(entry, snapshot.get("prediction_history")) if analysis_allowed else {}
        for match in draw_matches(draws):
            # Public content always comes from the canonical recorded contract,
            # never a stale prediction embedded in presentation-only draw data.
            match.pop("prediction", None)
            if analysis_allowed:
                current = _bound_current_analysis_context(match.get("current_analysis_context"), match, entry["id"])
                match.pop("current_analysis_context", None)
                if current is not None:
                    match["current_analysis_context"] = current
                key = ":".join((match["event_id"], *_pair(match)))
                prediction = records.get(key)
                if prediction and _valid_prediction(prediction, key, entry["id"]):
                    # Member presentation contract: an explicit allowlist. Internal
                    # times, model versions, sources and audit evidence stay private.
                    match["prediction"] = {k: deepcopy(prediction[k]) for k in _PUBLIC_PREDICTION_FIELDS
                                           if k in prediction}
                    context = prediction.get("forecast_context")
                    if isinstance(context, dict):
                        match["prediction"]["forecast_context"] = {
                            k: context[k] for k in ("tour", "surface", "best_of") if k in context}
                    price = prediction_price(prediction)
                    # An issued/archived price is shown alone. Both sides are shown only
                    # from the one stored quote that itself priced the pick (common origin).
                    if type(price) in (float, int) and math.isfinite(price) and price > 1:
                        match["prediction"]["odds"] = price
                        if prediction.get("prematch_quote") and not (prediction.get("odds") or prediction.get("historical_odds")):
                            match["prediction"]["player_prices"] = deepcopy(prediction["prematch_quote"]["prices"])
                            match["prediction"]["odds_kind"] = "prematch"
                    match["prediction"]["outcome"] = _effective_outcome(prediction, key, entry["id"])
                    if _publication_deadline_missed(prediction):
                        match["prediction"]["outcome_reason"] = "late_publication"
            else:
                match.pop("analysis_context", None)
                match.pop("current_analysis_context", None)
        if analysis_allowed:
            item["prediction_summary"] = {k: v for k, v in prediction_summary(entry, draws, records=records).items()
                                          if k not in ("first_frozen_at", "last_frozen_at")}
            item["tournament_stats"] = tournament_stats(entry, draws, records=records)
        tournaments.append(item)
    return {"schema": 1, "date": today, "tournaments": tournaments}
