"""Read-only API.SH history review. Emit aggregates, never a staged batch."""
from collections import Counter, defaultdict
from hashlib import sha256
import json
import math

import pyarrow as pa
import pyarrow.compute as pc
import pyarrow.parquet as pq

import apish_cdb_batch as batch
from apish_cdb_pilot import COLUMNS, slim
from tbt.data import sackmann_stats as box

# API.SH names mapped to the existing CDB box-score normalizer.
RAW = {
    "ace": "aces", "df": "double_faults", "svpt": "serve_points",
    "1stIn": "first_serves_in", "1stWon": "first_serve_points_won",
    "2ndWon": "second_serve_points_won", "SvGms": "service_games",
    "bpSaved": "break_points_saved", "bpFaced": "break_points_faced",
}
# One representative per raw counter, excluding mirrored and derived fields.
DIRECT = {"aces", "double_faults", "service_points_total", "first_serve_in_won_n",
          "first_serve_win_won_n", "second_serve_win_won_n", "service_games_played_n",
          "break_point_serve_win_won_n", "break_point_serve_win_total_n"}


def normalize(raw, winner_first):
    source = {}
    for side, player in zip(("w", "l"), raw if winner_first else raw[::-1]):
        for key, name in RAW.items():
            value = player.get(name)
            if type(value) is not int or value < 0:
                raise ValueError("Invalid source count")
            source[f"{side}_{key}"] = value
    return box.source_statistics(source, winner_is_p1=winner_first)


def per_set_count_conserved(stats, key, whole, sets):
    """Known per-set canonical counts may not contradict the whole count.

    A partial set series establishes a lower bound; a complete series must
    sum exactly. Reject malformed, negative, Boolean or nonintegral counts.
    """
    parts = [stats.get(f"{key[:3]}set{i}_{key[3:]}") for i in range(1, sets + 1)]
    known = [value for value in parts if value is not None]
    if any(type(value) not in (int, float) or not math.isfinite(value)
           or value < 0 or value != int(value) for value in known):
        return False
    return sum(known) <= whole and (len(known) != sets or sum(known) == whole)


def consistent(stats, data, raw):
    sets = int(stats["total_sets"])
    games = [(stats[f"p1_set{i}_games"], stats[f"p2_set{i}_games"]) for i in range(1, sets + 1)]
    tiebreaks = sum({a, b} == {6, 7} for a, b in games)
    if sum(a + b for a, b in games) - tiebreaks != sum(p["service_games"] for p in raw):
        return False
    if abs(raw[0]["service_games"] - raw[1]["service_games"]) > 1 + tiebreaks:
        return False
    for i, own in enumerate(raw):
        opp = raw[1 - i]
        held = own["service_games"] - own["break_points_faced"] + own["break_points_saved"]
        broken = opp["break_points_faced"] - opp["break_points_saved"]
        won = sum(pair[i] for pair in games)
        tb = sum(pair[i] == 7 and pair[1 - i] == 6 for pair in games)
        if held < 0 or held + broken + tb != won:
            return False
        side = f"p{i+1}_"
        points = data[side + "service_points_won_n"] + data[side + "return_points_won_n"]
        for name, value in (("games_won", won), ("points_won_n", points),
                            ("service_games_won_n", held), ("return_games_won_n", broken)):
            known = stats.get(side + name)
            if known is not None and (type(known) not in (int, float) or not math.isfinite(known)
                                      or known != value):
                return False
            if name != "games_won" and not per_set_count_conserved(stats, side + name, value, sets):
                # These derived game/point totals are not part of the box
                # normalizer's field set. Still reconcile all canonical set
                # evidence even when its matching whole-match key is NULL.
                return False
    for key in box.SACKMANN_COUNT_FIELDS.intersection(data):
        if not per_set_count_conserved(stats, key, data[key], sets):
            return False
    return True


def score_evidence(match):
    """Winner-first completed set scores plus optional, explicit tiebreak points."""
    games = box.source_score(match)
    if games is None:
        return None
    points = tuple(int(token.split("(")[1][:-1]) if "(" in token else None
                   for token in match["score"].split())
    return games, points


def merge_score_evidence(left, right):
    """Compare actual scores, not whitespace or missing optional TB detail.

    Every explicit tiebreak observation must agree, even if the first copy
    omitted that optional value. A malformed/unavailable score cannot attest
    a valid completed final.
    """
    if left is None or right is None:
        if left is right:
            return None
        raise ValueError("Incomplete conflicting source score")
    games, first = left
    if games != right[0]:
        raise ValueError("Conflicting source final score")
    merged = []
    for a, b in zip(first, right[1], strict=True):
        if a is not None and b is not None and a != b:
            raise ValueError("Conflicting source tiebreak score")
        merged.append(a if a is not None else b)
    return games, tuple(merged)


def propose(row, values, copies):
    from apish_event_identity import exact_event
    stats = json.loads(row["stats_json"], object_pairs_hook=batch.unique_object)
    if batch.additions(values, stats) is None:
        return {}, "unconfirmed"
    match, raw = copies[0]
    # Conflicting observations veto the match, including service games, which
    # are not considered by the older importer.
    if any(other != raw for _, other in copies):
        return {}, "raw_conflict"
    if not all(exact_event(m, row) for m, _ in copies):
        return {}, "identity"
    try:
        score = score_evidence(match)
        for other, _ in copies[1:]:
            score = merge_score_evidence(score, score_evidence(other))
    except ValueError:
        return {}, "score_disagreement"
    try:
        data = normalize(raw, str(row["winner_id"]) == str(row["player1_id"]))
        additions, conflicts = box.additions(stats, data)
        if conflicts or any(stats.get(k) is not None and abs(stats[k] - v) > 1e-8
                            for k, v in data.items()):
            return {}, "overlap"
        if not consistent(stats, data, raw):
            return {}, "inconsistent_totals"
    except (ValueError, KeyError, TypeError, OverflowError):
        return {}, "invalid"
    if any(stats.get(k) is not None for k in additions) or box.additions(stats | additions, data) != ({}, set()):
        raise ValueError("Non-additive or non-idempotent review")
    return additions, "proposed" if additions else "already_complete"


def candidates(history, pin, pids):
    manifest = history / "history_manifest.json"
    if batch.digest(manifest) != pin:
        raise ValueError("CDB manifest changed")
    years = json.loads(manifest.read_text(), object_pairs_hook=batch.unique_object)["years"]
    if not years:
        raise ValueError("Empty history")
    seen = set()
    for year, meta in sorted(years.items()):
        if not year.isdigit() or len(year) != 4 or meta["asset"] != f"history-{year}.parquet":
            raise ValueError("Invalid year partition")
        path = history / meta["asset"]
        f = pq.ParquetFile(path)
        if f.metadata.num_rows != meta["rows"] or batch.digest(path) != meta["sha256"]:
            raise ValueError("Invalid CDB partition")
        columns = [k for k in (*COLUMNS, "surface", "round_name", "best_of") if k in f.schema_arrow.names]
        for part in f.iter_batches(4096, columns=columns):
            ids = part.column("match_id").to_pylist()
            if any(not isinstance(mid, str) or not mid.strip() for mid in ids):
                raise ValueError("Invalid CDB identity")
            seen.update(ids)
            mask = pc.or_(*[pc.is_in(pc.cast(part.column(k), pa.string()), value_set=pids)
                            for k in ("player1_id", "player2_id")])
            for row in part.filter(mask).to_pylist():
                item = slim(row, totals=True)
                if item:
                    yield year, item, row
        if batch.digest(path) != meta["sha256"]:
            raise ValueError("CDB partition changed")
    if len(seen) != sum(meta["rows"] for meta in years.values()) or batch.digest(manifest) != pin:
        raise ValueError("Duplicate CDB identity or changed manifest")


def colliding_ids(archive):
    """Group every source ID before CDB score/pairing filters can hide copies."""
    from apish_event_identity import _SURFACES
    from tennis_collect import full
    identities = {}
    collisions = set()
    for page in archive:
        for request, response in page["responses"].items():
            tour = request.split("/")[1]
            if (not isinstance(response, dict) or not isinstance(response.get("player"), dict)
                    or not isinstance(response.get("matches"), list)):
                raise ValueError("Malformed archived history response")
            name = full(response["player"].get("name"))
            for m in response["matches"]:
                if not isinstance(m, dict):
                    raise ValueError("Malformed archived history match")
                key = m.get("match_id")
                if not isinstance(key, str) or not key.strip():
                    continue
                if not isinstance(m.get("opponent"), dict):
                    raise ValueError("Malformed archived opponent")
                opponent = full(m["opponent"].get("name"))
                pair = sorted((name, opponent))
                result = m.get("result")
                winner = name if result == "win" else opponent if result == "loss" else None
                # Both player-history perspectives use a winner-first score,
                # while the original counters follow the requesting player.
                # Orient the raw counters by the exact normalized name pair.
                raw = [m.get("stats"), m.get("opponent_stats")]
                if name != pair[0]:
                    raw.reverse()
                surface = m.get("surface")
                identity = (m.get("date"), *pair, m.get("round"), m.get("tournament"),
                            tour, winner, _SURFACES.get(str(surface), surface),
                            json.dumps(m.get("best_of"), sort_keys=True),
                            json.dumps(raw, sort_keys=True))
                score = score_evidence(m)
                if key not in identities:
                    identities[key] = (identity, score)
                    continue
                previous, prior_score = identities[key]
                if previous != identity:
                    collisions.add(key)
                try:
                    score = merge_score_evidence(prior_score, score)
                except ValueError:
                    collisions.add(key)
                else:
                    identities[key] = (previous, score)
    return collisions


def ambiguous_sources(copies, collisions, associations=None):
    """Reject non-bijective links, including copies rejected before pairing."""
    owners = defaultdict(set)
    for source_id, matches in (associations or {}).items():
        owners[source_id].update(matches)
    rejected = set()
    for mid, observations in copies.items():
        ids = set()
        for match, _ in observations:
            source_id = match.get("match_id")
            if not isinstance(source_id, str) or not source_id.strip():
                rejected.add(mid)
                continue
            if source_id in collisions:
                rejected.add(mid)
            ids.add(source_id)
            owners[source_id].add(mid)
        if len(ids) != 1:
            rejected.add(mid)
    for matches in owners.values():
        if len(matches) > 1:
            rejected.update(matches)
    return rejected


def review(history, pages, tree, tree_sha, manifest_sha256, *, observe_proposal=None):
    from apish_archive_review import read_pages
    archive = read_pages(tree, pages, tree_sha)
    collisions = colliding_ids(archive)
    requests = [key for page in archive for key in page["responses"]]
    pids = pa.array(sorted({key.split("/")[2] for key in requests}), type=pa.string())
    rows = {}
    copies = defaultdict(list)
    associations = defaultdict(set)

    def inputs():
        for year, item, row in candidates(history, manifest_sha256, pids):
            rows[item["id"]] = year, row
            yield item

    def observe(mid, match, raw):
        copies[mid].append((match, raw))

    def observe_candidates(match, ids):
        source_id = match.get("match_id")
        if isinstance(source_id, str) and source_id.strip():
            associations[source_id].update(ids)

    evidence, conflicts, counts = batch.pair(archive, inputs(), observe_copy=observe,
                                             observe_candidates=observe_candidates)
    if not evidence or set(evidence) != set(copies) or counts["rejected_matches"] or counts["rejected_pages"]:
        raise ValueError("Incomplete pairing")
    fields, reasons, totals = Counter(), Counter(), Counter()
    years = defaultdict(Counter)
    fingerprint = sha256()
    ambiguous = ambiguous_sources(copies, collisions, associations)
    ambiguous_fields = 0
    for mid in sorted(evidence):
        year, row = rows[mid]
        if mid in conflicts:
            reasons["legacy_conflict"] += 1
            continue
        adds, reason = propose(row, evidence[mid][0], copies[mid])
        if adds and mid in ambiguous:
            ambiguous_fields += len(adds)
            reasons["ambiguous_source_id"] += 1
            continue
        reasons[reason] += 1
        if adds:
            if observe_proposal is not None:
                observe_proposal(mid, int(year), dict(adds))
            fields.update(k[3:] for k in adds)
            numbers = dict(matches=1, fields=len(adds), direct=sum(k[3:] in DIRECT for k in adds),
                           legacy=len(batch.APPROVED.intersection(adds)))
            years[year].update(numbers)
            totals.update(numbers)
            fingerprint.update(json.dumps([mid, adds], sort_keys=True, allow_nan=False).encode() + b"\n")
    return dict(mode="extended_dry_run", tree=tree_sha, history_manifest=manifest_sha256,
                responses=len(requests), pairing=counts, unique_matches=len(evidence),
                ambiguous_fields=ambiguous_fields, decisions=reasons, totals=totals, years=years, by_field=fields,
                proposal_sha256=fingerprint.hexdigest(), overwrites=0, replay_delta=0)
