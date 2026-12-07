"""Evaluate Sackmann pilot waves against a manifest-verified canonical snapshot."""
from collections import Counter, defaultdict, deque
from datetime import date, timedelta
import math
from decimal import Decimal
from pathlib import Path
from tbt.data.tennis_score import compare_evidence, normalize_score, same_sets
from tbt.data.player_identity import normalize_player_name
from tbt.services.statistics_gapfill import event_id, identity_quarantined


def independent(witnesses, excluded):
    remaining=[w for w in witnesses if w[0]!=excluded]
    if len(remaining)<2:
        return False
    return any(x[1]!=y[1] and x[2]!=y[2] and x[3]!=y[3]
               for i,x in enumerate(remaining) for y in remaining[i+1:])


def biographic_candidates(tour, source_players, profiles):
    """Build both directions across the profile inventory, not target rows."""
    index = defaultdict(set)
    for (profile_tour, canonical), profile in profiles.items():
        if profile_tour == tour and profile.get("dob") and profile.get("country"):
            for name in profile.get("names", ()):
                if name:
                    index[(name, profile["dob"], profile["country"])].add(canonical)
    links, reverse = defaultdict(set), defaultdict(set)
    for (source_tour, external), player in source_players.items():
        if source_tour != tour or not all(player.get(k) for k in ("name", "dob", "country")):
            continue
        for canonical in index.get((player["name"], player["dob"], player["country"]), ()):
            links[external].add(canonical)
            reverse[canonical].add(external)
    return links, reverse


class MatchHistoryIdentity:
    """A tour-scoped bijection, with canonical holds shared across aliases."""

    def __init__(self, namespace, table, held_canonical, *, legacy_dob=False):
        self.namespace = namespace
        self.table = table
        self.held = held_canonical
        self.legacy_dob = legacy_dob
        self.witnesses = defaultdict(list)
        self.links = defaultdict(set)
        self.reverse = defaultdict(set)
        self.owners = defaultdict(set)
        for (source, external), entry in table.items():
            if source == namespace and entry["status"] == "confirmed":
                self.owners[str(entry["cdb_player_id"])].add(external)

    def observe(self, match_id, tournament, ids):
        (e1, c1), (e2, c2) = ids
        if not all((match_id, tournament, e1, c1, e2, c2)) or e1 == e2 or c1 == c2:
            return
        held_match = not self.legacy_dob and (c1 in self.held or c2 in self.held)
        for (external, canonical), (opponent, other) in (ids, ids[::-1]):
            # A newly held player can remove positive evidence but must never
            # erase a contradictory link and make a second pass permissive.
            self.links[external].add(canonical)
            self.reverse[canonical].add(external)
            if not held_match:
                self.witnesses[(external, canonical)].append((match_id, tournament, opponent, other))

    def compatible(self, external, canonical):
        if not external or not canonical or canonical in self.held:
            return False
        previous = self.table.get((self.namespace, external), {})
        evidence = previous.get("evidence") or {}
        if previous.get("status") == "quarantine" and evidence.get("large_conflict_matches"):
            return False
        if previous.get("status") == "confirmed" and str(previous["cdb_player_id"]) != canonical:
            return False
        if (self.links[external] - {canonical} or self.reverse[canonical] - {external}
                or self.owners[canonical] - {external}):
            return False
        return True

    def verified(self, external, canonical, target):
        if not self.compatible(external, canonical):
            return False
        previous = self.table.get((self.namespace, external), {})
        evidence = previous.get("evidence") or {}
        if self.legacy_dob and previous.get("status") == "confirmed" and evidence.get("method") == "exact_normalized_name_and_dob":
            return True  # Preserve only the original pilots' reviewed behavior.
        return (self.links[external] == {canonical} and self.reverse[canonical] == {external}
                and independent(self.witnesses[(external, canonical)], target))


def identity_method(identity, tour, source_players, profiles, known, bio, external, canonical, target):
    """Only independent match history confirms a seasonal player identity.

    Profile data, including DOB copied from Sackmann, can nominate candidates
    or veto contradictions; it cannot corroborate its own source. The legacy
    pilot's separate identity path remains unchanged.
    """
    if not identity.compatible(external, canonical):
        return None
    source = source_players.get((tour, external), {})
    profile = profiles.get((tour, canonical), {})
    if profile.get("identity_conflict") or any(source.get(field) and profile.get(field) and source[field] != profile[field]
           for field in ("dob", "hand")):
        return None
    links, reverse = bio
    # Neither route can override contradictory history, existing mappings,
    # holds, or competing exact profile identities in either direction.
    if links[external] - {canonical} or reverse[canonical] - {external}:
        return None
    if identity.verified(external, canonical, target):
        return "independent_match_history"
    return None


IDENTITY_REASONS = ("conflict", "ambiguous_name", "missing_in_cdb_evidence",
                    "insufficient_independent_witnesses", "unresolved")


def identity_name_index(tour, known, profiles):
    """Diagnostic only: exact observed names and aliases of observed CDB IDs."""
    names = defaultdict(set)
    for (pt, cid), observed in known.items():
        if pt == tour:
            for name in observed | set(profiles.get((pt, cid), {}).get("names", ())):
                if name:
                    names[name].add(cid)
    return names


def endpoint_identity_failure(identity, tour, source_players, profiles, known, bio,
                              names, eid, raw_name, expected, target):
    """Explain a failed endpoint without changing identity admission.

    Missing evidence is NOT proof that a player does not exist in CDB.
    Precedence is conflict, ambiguous name, missing evidence, too few witnesses,
    unresolved. Only count an endpoint if its existing verification fails.
    """
    if not eid:
        return "unresolved"
    options = identity.links[eid] | bio[0][eid]
    if expected is not None:
        candidate = expected
    else:
        candidate = next(iter(options)) if len(options) == 1 else None
    if candidate and identity_method(identity, tour, source_players, profiles, known,
                                     bio, eid, candidate, target):
        return None
    previous = identity.table.get((identity.namespace, eid), {})
    previous_id = str(previous.get("cdb_player_id") or "")
    considered = set(options)
    if expected:
        considered.add(expected)
    if previous.get("status") == "confirmed" and previous_id:
        considered.add(previous_id)
    if (previous.get("status") == "quarantine"
            and (previous.get("evidence") or {}).get("large_conflict_matches")):
        return "conflict"
    source = source_players.get((tour, eid), {})
    for cid in considered:
        profile = profiles.get((tour, cid), {})
        if (not identity.compatible(eid, cid)
                or bio[0][eid] - {cid} or bio[1][cid] - {eid}
                or profile.get("identity_conflict")
                or any(source.get(field) and profile.get(field) and source[field] != profile[field]
                       for field in ("dob", "hand"))):
            return "conflict"
    named = set()
    keys = {normalize_player_name(raw_name), source.get("name", "")} - {""}
    for key in keys:
        named.update(names.get(key, ()))
    if len(named) > 1:
        return "ambiguous_name"
    if not considered and not named:
        return "missing_in_cdb_evidence" if keys else "unresolved"
    if not any((tour, cid) in known for cid in considered | named):
        return "missing_in_cdb_evidence"
    return "insufficient_independent_witnesses"


def row_identity_failure(identity, tour, source_players, profiles, known, bio,
                         names, endpoints, target):
    reasons = {endpoint_identity_failure(identity, tour, source_players, profiles,
                                          known, bio, names, eid, name, cid, target)
               for eid, name, cid in endpoints}
    return next((reason for reason in IDENTITY_REASONS if reason in reasons), "unresolved")


def public_number(value):
    # Invalid old stats can be arbitrary strings. Never echo those to public CI.
    return value if type(value) in (int, float) and math.isfinite(value) else None


def major_sample(match, incoming, major, family, orientation, rule, origins):
    """Keep provenance private; raw count comparisons are not source verdicts."""
    old = match.stats or {}
    fields = [{"field":k, "cdb_value":public_number(old[k]),
               "sackmann_value":public_number(incoming[k])} for k in sorted(major)]
    raw = getattr(match, "provider_payload", {}) or {}
    marker = raw.get("_tbt_statistics") or {}
    provenance = {k:marker.get(k) for k in ("source","schema","status","fetched_at","event_id")} if isinstance(marker,dict) else {}
    return {"match_id":str(match.match_id), "provider_event_id":event_id(match),
            "source_family":family, "winner_side":orientation, "rule":rule,
            "fields":fields, "origins":origins, "canonical_statistics_provenance":provenance,
            "verdict":"unresolved"}


def select_major_conflict_samples(records, limit=20):
    """Deterministic distinct-match sample: prefer 10 ace and 10 DF matches.

    Within each metric round-robin family/winner strata, then fill remaining
    places from the other metric or other major fields. No raw identifiers in
    the public projection; use a run-local ordinal linked in the private report.
    """
    ordered = sorted(records, key=lambda row: row["match_id"])
    picked = []
    used = set()

    def take(metric, quota):
        groups = defaultdict(deque)
        for row in ordered:
            for field in row["fields"]:
                if metric is None or field["field"].split("_", 1)[1] == metric:
                    groups[row["source_family"],row["winner_side"]].append((row,field))
                    break
        keys = sorted(groups)
        count = 0
        while count < quota and len(picked) < limit and any(groups.values()):
            for key in keys:
                if count >= quota or len(picked) >= limit:
                    break
                group = groups[key]
                while group and group[0][0]["match_id"] in used:
                    group.popleft()
                if group:
                    row, field = group.popleft()
                    used.add(row["match_id"])
                    picked.append((row,field))
                    count += 1
    take("aces", limit // 2)
    take("double_faults", limit - limit // 2)
    take("aces", limit - len(picked))
    take("double_faults", limit - len(picked))
    take(None, limit - len(picked))
    public, private = [], []
    for i, (row, field) in enumerate(picked, 1):
        token = f"sample-{i:03d}"
        sample = {"event_id":token, "source_family":row["source_family"],
                  "winner_side":row["winner_side"], **field, "verdict":"unresolved"}
        public.append(sample)
        private.append({**row, "sample_id":token, "sampled_field":field["field"]})
    return public, private


MAJOR_FIELDS = frozenset({"aces", "double_faults", "service_points_won", "service_points_total",
                          "service_points_won_n", "service_points_total_n"})


def large_conflict_fields(existing, incoming, conflicts):
    """Same reviewed thresholds, with field-level evidence for diagnosis."""
    fields = set()
    for key in conflicts:
        side, field = key.split("_", 1)
        if existing.get(key) is None or incoming.get(key) is None:
            continue
        if field not in MAJOR_FIELDS:
            continue
        if type(existing[key]) not in (float,int):
            fields.add(key)
            continue
        old, new = (Decimal(str(stats[key])) for stats in (existing, incoming))
        if not old.is_finite() or not new.is_finite():
            fields.add(key)
            continue
        if field in {"aces", "double_faults"}:
            limit = 2
        elif field == "service_points_won":
            limit = Decimal("0.05")
        elif field in {"service_points_total", "service_points_won_n", "service_points_total_n"}:
            limit = abs(old) * Decimal("0.05")
        if abs(old - new) > limit:
            fields.add(key)
    return fields


def large_conflict_sides(existing, incoming, conflicts):
    """Identify the server from canonical p1/p2 fields, regardless of winner."""
    return {key.split("_", 1)[0] for key in large_conflict_fields(existing, incoming, conflicts)}


def source_family(origin):
    name = Path(origin["file"]).name
    return next((family for family in ("qual_chall", "futures", "qual_itf")
                 if f"_{family}_" in name), "main")


def major_conflict_diagnostics(existing, incoming, major):
    """Count direction and a counterfactual swap; NEVER use it for admission."""
    directions = Counter()
    for key in major:
        field = key.split("_", 1)[1]
        old, new = existing[key], incoming[key]
        if (type(old) not in (int, float) or type(new) not in (int, float)
                or not Decimal(str(old)).is_finite() or not Decimal(str(new)).is_finite()):
            direction = "invalid"
        else:
            direction = "incoming_higher" if new > old else "incoming_lower" if new < old else "equal"
        directions[f"{field}:{direction}"] += 1
    swapped = {("p2_" if k.startswith("p1_") else "p1_") + k.split("_", 1)[1]: v
               for k, v in incoming.items() if k.startswith(("p1_", "p2_"))}
    comparable = {k for k in incoming if k.split("_", 1)[-1] in MAJOR_FIELDS
                  and existing.get(k) is not None}
    # Same compared fields, both sides present, no missing-field advantage.
    if (not major or not comparable or not comparable <= swapped.keys()
            or {k.split("_", 1)[0] for k in comparable} != {"p1", "p2"}):
        swap = "insufficient_comparable_evidence"
    elif not large_conflict_fields(existing, swapped, comparable):
        swap = "swapped_clears_major_on_same_fields"
    else:
        swap = "swapped_still_has_major"
    return directions, swap


def oriented_canonical_ids(match):
    p1, p2, winner = (str(getattr(match, key) or "") for key in ("player1_id", "player2_id", "winner_id"))
    if not p1 or not p2 or p1 == p2 or winner not in (p1, p2):
        return None
    return (p1, p2) if winner == p1 else (p2, p1)


def candidate_pool(matches, row, start):
    """Same date/round contract for both name and canonical-ID searches."""
    from cdb_sackmann_csv_stage import round_key
    end = start + timedelta(days=21 if row.get("tourney_level") == "G" else 14)
    return [m for m in matches if start <= m.scheduled_at.date() <= end
            and round_key(m.round_name) == round_key(row["round"])]


def service_orientation_evidence(match, incoming):
    """Read-only same-unit diagnosis against complete source-native set counts.

    Provider-side labels survive canonical p1/p2 swaps. Require the exact event
    identity and both complete per-set count pairs. Never use a better match
    after swapping to admit cells or reinterpret populated canonical stats.
    """
    from tbt.services.cdb_fill_fields import valid, equivalent
    raw = getattr(match, "provider_payload", {}) or {}
    marker = raw.get("_tbt_statistics_by_set") or {}
    identity = raw.get("_tbt_event_identity") or {}
    eid = event_id(match)
    if (not eid or not isinstance(marker, dict) or not isinstance(identity, dict)
            or marker.get("schema") != 1 or marker.get("source") != "tennisapi1"
            or marker.get("orientation") != "provider_home_away"
            or marker.get("scope") != "post_match_only"
            or str(marker.get("event_id")) != eid or str(identity.get("event_id")) != eid
            or identity.get("status") != "finished"):
        return "missing_verified_provider_set_evidence"
    home, away = str(identity.get("home") or ""), str(identity.get("away") or "")
    p1, p2 = str(match.player1_id), str(match.player2_id)
    if not home or home == away or {home, away} != {p1, p2}:
        return "provider_identity_mismatch"
    existing = match.stats or {}
    n = existing.get("total_sets")
    sets = marker.get("sets")
    if (type(n) not in (int, float) or n not in (2, 3, 4, 5)
            or not isinstance(sets, dict) or set(sets) != {str(i) for i in range(1, int(n)+1)}):
        return "incomplete_provider_sets"
    independent = {}
    for native, cid in (("home", home), ("away", away)):
        side = "p1" if cid == p1 else "p2"
        won = total = 0
        for fields in sets.values():
            if not isinstance(fields, dict):
                return "incomplete_provider_counts"
            a = fields.get(native + "_service_points_won_n")
            b = fields.get(native + "_service_points_total_n")
            legacy_total = fields.get(native + "_service_points_total")
            if b is not None and legacy_total is not None and not equivalent(
                    side + "_service_points_total_n", b, legacy_total):
                return "provider_set_ratio_count_conflict"
            if b is None:
                b = legacy_total
            rate_key = side + "_service_points_won"
            rate = fields.get(native + "_service_points_won")
            if not valid(side + "_service_points_total_n", b) or b == 0:
                return "incomplete_provider_counts"
            # The existing parse_statistics producer persists the exact fraction
            # and verified denominator, not necessarily a numerator field.
            # Accept reconstruction only when the fraction identifies an
            # integral point count at floating-point precision, never round an
            # approximate percentage into a plausible count.
            if a is None:
                if not valid(rate_key, rate):
                    return "incomplete_provider_counts"
                product = rate * b
                if abs(product - round(product)) > 1e-6:
                    return "incomplete_provider_counts"
                a = round(product)
            if not valid(side + "_service_points_won_n", a) or not 0 <= a <= b:
                return "incomplete_provider_counts"
            if rate is not None and (not valid(rate_key, rate) or abs(rate - a/b) > 1e-8):
                return "provider_set_ratio_count_conflict"
            won += a
            total += b
        independent[side + "_service_points_won"] = won/total
        independent[side + "_service_points_won_n"] = won
        independent[side + "_service_points_total_n"] = total
    rates = ("p1_service_points_won", "p2_service_points_won")
    if not all(valid(k, existing.get(k)) and valid(k, incoming.get(k)) for k in rates):
        return "missing_or_invalid_whole_match_ratios"
    # Count corroboration is also required before classifying a source agreement.
    if not all(k in incoming and equivalent(k, incoming[k], v)
               for k, v in independent.items()):
        return "sackmann_provider_counts_disagree"
    direct = all(equivalent(k, existing[k], independent[k]) for k in rates)
    reverse = all(equivalent(k, existing[k], independent[("p2_" if k.startswith("p1_") else "p1_")+k[3:]])
                  for k in rates)
    if direct and not reverse:
        return "canonical_rates_direct_confirmed"
    if reverse and not direct:
        return "canonical_rates_reverse_corroborated"
    return "ambiguous_or_different_canonical_rates"


def wave_quality_gate(matched, large_conflicts):
    """Measure major conflicts before excluding them; minor conflicts do not count."""
    if not 0 <= large_conflicts <= matched:
        raise ValueError("invalid_wave_conflict_counts")
    # The reviewed 3% ceiling is exclusive and uses pre-quarantine counts.
    return matched > 0 and 100 * large_conflicts < 3 * matched


def season_quality_gate(counts):
    """Recalculate both strict seasonal acceptance limits; fail closed."""
    raw, unconfirmed = counts.get("raw_rows"), counts.get("player_identity_unconfirmed_rows")
    matched, large = counts.get("matched"), counts.get("large_conflict_matches")
    if any(type(n) is not int for n in (raw, unconfirmed, matched, large)):
        return False
    return (raw > 0 and 0 <= unconfirmed <= raw and 0 <= large <= matched <= raw
            and 100 * unconfirmed < 30 * raw and wave_quality_gate(matched, large))


def pilot_plan(root, history, paths, manifest, existing, wave, *, profiles_path=None):
    from cdb_sackmann_csv_stage import (
        read_sources, round_key, canonical_score, source_score, source_statistics,
        additions, POLICY, REGISTRY, relevant_years, held_canonical_ids,
        read_players, profile_index, season_parts, source_files,
    )
    from tbt.data.history_snapshot import load_partitions
    from recover_cdb_opponent_service_rates import _sha,_storage

    seasonal = wave.startswith("season-")
    tour, year = season_parts(wave) if seasonal else ("wta", None)
    namespace = "sackmann:" + tour
    clean, rejects, counts = read_sources(root, paths, manifest)
    by_family = defaultdict(Counter)
    if seasonal:
        for item in (*clean, *rejects):
            for origin in item["origins"]:
                by_family[source_family(origin)]["raw_rows"] += 1
    targets = {item["key"] for item in clean} if seasonal else set()
    observed = clean
    if seasonal:
        # All pinned same-tour seasons are evidence only. Keep the requested
        # target scope unchanged, including the pilot exclusions. Deduplicate
        # across the entire archive before establishing positive witnesses.
        evidence_paths = [p for p in source_files(root) if p.parent.name == tour]
        complete, evidence_rejects, evidence_counts = read_sources(root, evidence_paths, manifest)
        accepted_keys = {item["key"] for item in complete}
        ambiguous = targets - accepted_keys
        for item in clean:
            if item["key"] in ambiguous:
                rejects.append({"reason": "conflicting_duplicate", "origins": item["origins"]})
        targets &= accepted_keys
        target_rows = {item["key"]: item for item in clean if item["key"] in targets}
        observed = [target_rows.get(item["key"], item) for item in complete]
    pairs = defaultdict(list)
    dates = {}
    for item in observed:
        r = item["row"]
        start = r["tourney_date"]
        if start not in dates:
            try:
                dates[start] = date.fromisoformat(start)
            except ValueError:
                dates[start] = None
        names = tuple(sorted(normalize_player_name(r[k]) for k in ("winner_name", "loser_name")))
        if all(names) and names[0] != names[1]:
            pairs[names]
    known = defaultdict(set)
    years = relevant_years(history, evidence_paths if seasonal else paths)
    for part in years:
        for m in load_partitions(history, years=[part]):
            if str(m.tour).lower() != tour:
                continue
            key = tuple(sorted((normalize_player_name(m.player1_name), normalize_player_name(m.player2_name))))
            if seasonal:
                for pid, name in ((m.player1_id, m.player1_name), (m.player2_id, m.player2_name)):
                    if pid:
                        known[(tour, str(pid))].add(normalize_player_name(name))
            if key in pairs:
                pairs[key].append(m)

    evaluated=[]
    unmatched=[]
    diagnostics=defaultdict(list)
    formats=defaultdict(list)
    old_pool=Counter()
    for item in observed:
        is_target = not seasonal or item["key"] in targets
        r=item["row"]
        w,l=(normalize_player_name(r[k]) for k in ("winner_name","loser_name"))
        start=dates[r["tourney_date"]]
        if start is None or not w or not l or w == l:
            if is_target:
                rejects.append({"reason":"invalid_source_identity_or_date","origins":item["origins"]})
            continue
        end=start+timedelta(days=21 if r.get("tourney_level")=="G" else 14)
        pool=[m for m in pairs[tuple(sorted((w,l)))]
              if start<=m.scheduled_at.date()<=end and round_key(m.round_name)==round_key(r["round"])]
        oriented=[]
        for m in pool:
            if not m.player1_id or not m.player2_id or str(m.winner_id) not in (str(m.player1_id),str(m.player2_id)):
                continue
            names=(normalize_player_name(m.player1_name),normalize_player_name(m.player2_name))
            if str(m.winner_id)!=str(m.player1_id):
                names=names[::-1]
            if names==(w,l):
                oriented.append(m)
        if len(oriented)!=1:
            reason="multiple_cdb_candidates" if oriented else "missing_in_cdb"
            if is_target:
                if seasonal:
                    unmatched.append((item,reason))
                else:
                    rejects.append({"reason":reason,"origins":item["origins"]})
            continue
        m=oriented[0]
        old_pool["unique_oriented"]+=1
        winning=str(m.winner_id)
        losing=str(m.player2_id if winning==str(m.player1_id) else m.player1_id)
        ids=[(str(r["winner_id"] or "").strip(),winning),(str(r["loser_id"] or "").strip(),losing)]
        old=source_score(r)
        old_witness=canonical_score(m)
        if old_witness and winning!=str(m.player1_id):
            old_witness=tuple((b,a) for a,b in old_witness)
        old_exact=bool(old and old_witness==old and str(m.best_of)==str(r["best_of"]))
        rule,reason=compare_evidence(r,m)
        if old_exact:
            old_pool["old_exact"]+=1
        else:
            diagnostics[reason].append(str(m.match_id))
            text=r.get("score","")
            if "(" in text: formats["tiebreak_points_notation"].append(str(m.match_id))
            if any(len(part.split("-")[0])>=2 and part.split("-")[0].isdigit()
                   or len(part.split("-")[-1])>=2 and part.split("-")[-1].isdigit()
                   for part in text.split() if "-" in part):
                formats["unbracketed_long_decider"].append(str(m.match_id))
            if "[" in text: formats["bracket_match_tiebreak"].append(str(m.match_id))
            if ":" in text: formats["colon_delimiter"].append(str(m.match_id))
            if any(len(t)==2 and t.isdigit() for t in text.split()):
                formats["compact_set"].append(str(m.match_id))
            if reason=="exact_set_games" and m.best_of is None:
                formats["exact_sets_cdb_best_of_missing"].append(str(m.match_id))
        evaluated.append((item,m,ids,old_exact,rule,reason,len(pool)))

    table={(e["source"],str(e["external_player_id"])):e for e in existing}
    if len(table)!=len(existing):
        raise ValueError("duplicate_existing_mapping")
    source_players = read_players(root, manifest, True) if seasonal else read_players(root, manifest)
    profiles = profile_index(profiles_path, known, include_unobserved=True) if seasonal and profiles_path else {}
    bio = biographic_candidates(tour, source_players, profiles) if seasonal else ({}, {})
    held_canonical = held_canonical_ids(table.values())
    identity = MatchHistoryIdentity(namespace, table, held_canonical, legacy_dob=not seasonal)
    target_counts = Counter(str(m.match_id) for _,m,*_ in evaluated)
    for item, m, ids, _, rule, _, pool_size in evaluated:
        mid = str(m.match_id)
        if (rule == "A" and pool_size == 1 and not identity_quarantined(m)
                and (not seasonal or target_counts[mid] == 1)):
            identity.observe(mid, item["row"]["tourney_id"], ids)

    def method(eid, cid, target):
        if not seasonal:
            return "independent_match_history" if identity.verified(eid, cid, target) else None
        return identity_method(identity, tour, source_players, profiles, known, bio, eid, cid, target)

    def verified(eid, cid, target):
        return bool(method(eid, cid, target))

    # Diagnostics do not feed any admission or matching predicate.
    name_index = identity_name_index(tour, known, profiles) if seasonal else {}

    def explain(row, ids=None, target=None):
        expected = dict(ids or ())
        endpoints = [(str(row.get(side+"_id") or "").strip(), row.get(side+"_name"),
                      expected.get(str(row.get(side+"_id") or "").strip()))
                     for side in ("winner","loser")]
        return row_identity_failure(identity, tour, source_players, profiles, known,
                                    bio, name_index, endpoints, target)

    # The first pass is ONLY a frozen source of independent exact-name/score
    # witnesses. An alias target recovered below never becomes a witness.
    id_route = Counter()
    recovered_keys = set()
    if seasonal:
        # A history-proven identity can recover a fixture despite different
        # display names. Profile candidates may only help search or veto.
        # Both endpoints must be verified before an ID pair can be searched.
        wanted = {}
        cache = {}
        for item, _ in unmatched:
            row = item["row"]
            endpoints = tuple(str(row.get(k) or "").strip() for k in ("winner_id", "loser_id"))
            resolved = []
            for eid in endpoints:
                if eid not in cache:
                    options = identity.links[eid] | bio[0][eid]
                    cache[eid] = (next(iter(options)) if len(options) == 1
                                  and verified(eid, next(iter(options)), None) else None)
                resolved.append(cache[eid])
            if all(resolved) and resolved[0] != resolved[1]:
                wanted[item["key"]] = (endpoints, tuple(resolved))
        by_ids = {tuple(sorted(cids)): [] for _, cids in wanted.values()}
        if by_ids:
            # A second read of the immutable snapshot avoids retaining every
            # unrelated match in memory; no provider calls or mutable writes.
            for part in years:
                for m in load_partitions(history, years=[part]):
                    if str(m.tour).lower() != tour:
                        continue
                    # Count even an incomplete/winner-ambiguous competing
                    # fixture. Do not select one by filtering away a rival.
                    pair = tuple(sorted((str(m.player1_id or ""), str(m.player2_id or ""))))
                    if pair in by_ids:
                        by_ids[pair].append(m)
        remaining = []
        for item, prior_reason in unmatched:
            if item["key"] not in wanted or prior_reason != "missing_in_cdb":
                remaining.append((item, prior_reason))
                continue
            endpoints, cids = wanted[item["key"]]
            row = item["row"]
            pool = candidate_pool(by_ids[tuple(sorted(cids))], row, dates[row["tourney_date"]])
            # Do not disambiguate multiple meetings by the same source score.
            # A winner contradiction is not a recoverable name-format problem.
            if len(pool) != 1 or oriented_canonical_ids(pool[0]) != cids:
                id_route["id_pair_missing_or_ambiguous_or_winner_conflict"] += 1
                remaining.append((item, prior_reason))
                continue
            m = pool[0]
            mid = str(m.match_id)
            if identity_quarantined(m) or not all(verified(eid, cid, mid) for eid, cid in zip(endpoints, cids)):
                id_route["id_pair_identity_or_hold_rejected"] += 1
                remaining.append((item, prior_reason))
                continue
            rule, reason = compare_evidence(row, m)
            if not rule:
                id_route["id_pair_score_rejected"] += 1
                remaining.append((item, prior_reason))
                continue
            evaluated.append((item, m, list(zip(endpoints, cids)), False, rule, reason, len(pool)))
            recovered_keys.add(item["key"])
            id_route["id_pair_recovered_before_final_gates"] += 1
        unmatched = remaining
        # The alias path may reveal another source row for a canonical match.
        # Remove every such match from positive history, retain contradictions,
        # and recheck all identities and match uniqueness before staging.
        target_counts = Counter(str(m.match_id) for _,m,*_ in evaluated)
        for link, witnesses in identity.witnesses.items():
            identity.witnesses[link] = [v for v in witnesses if target_counts[v[0]] == 1]

    # Preserve identity-first accounting, and separately report actual recovered
    # matches and local additions; mere reclassification is not success.
    for item, reason in unmatched:
        row = item["row"]
        ids = [str(row.get(k) or "").strip() for k in ("winner_id", "loser_id")]
        options = [identity.links[eid] | bio[0][eid] for eid in ids]
        if any(cids & held_canonical for cids in options):
            rejection = "large_conflict_player"
        elif not all(len(cids) == 1 and verified(eid, next(iter(cids)), None)
                     for eid, cids in zip(ids, options)):
            rejection = "player_identity_unconfirmed"
        else:
            rejection = reason
        detail = {"reason":rejection,"match_reason":reason,"origins":item["origins"]}
        if rejection == "player_identity_unconfirmed":
            detail["identity_failure"] = explain(row)
        rejects.append(detail)

    eligible_pairs = {(eid, cid) for item, _, ids, *_ in evaluated
                      if not seasonal or item["key"] in targets for eid, cid in ids}
    identity_pairs = eligible_pairs if seasonal else set(identity.witnesses) & eligible_pairs
    for eid, cid in sorted(identity_pairs):
        confirmed_method = method(eid, cid, None)
        if confirmed_method:
            k=(namespace,eid)
            if k not in table or table[k]["status"]!="confirmed":
                source = source_players.get((tour,eid),{})
                profile = profiles.get((tour,cid),{})
                evidence = {"method":confirmed_method, "source_player":source,
                            "matches":sorted(set(identity.witnesses[(eid,cid)]))}
                wikidata = source.get("wikidata")
                if seasonal and wikidata and profile.get("wikidata") == wikidata:
                    evidence["corroborating_wikidata"] = wikidata
                table[k]={"source":k[0],"external_player_id":eid,"cdb_player_id":cid,
                          "status":"confirmed","evidence":evidence}
    if wave=="pilot-original":
        # Rows without a target belong to the expanded/remainder cohort only.
        rejects=[]
    selected=[]
    rules=Counter()
    by_season=defaultdict(Counter)
    fields,groups,conflicts=Counter(),Counter(),Counter()
    major_directions, swap_diagnostics, matched_identity = Counter(), Counter(), Counter()
    major_by_family = defaultdict(Counter)
    service_evidence = Counter()
    winner_counts = defaultdict(Counter)
    sample_candidates = []
    identity_failures = defaultdict(Counter)
    blocked=defaultdict(set)
    candidates=[]
    for item,m,ids,old_exact,rule,reason,pool_size in evaluated:
        mid=str(m.match_id)
        r=item["row"]
        season=Path(item["origins"][0]["file"]).stem[-4:]
        if (seasonal and item["key"] not in targets) or (not seasonal and old_exact!=(wave=="pilot-original")):
            continue
        if not rule or (wave=="pilot-original" and rule!="A"):
            pass
        elif identity_quarantined(m) or pool_size!=1 or target_counts[mid]!=1:
            reason="canonical_identity_ambiguous"
        elif any(cid in held_canonical for _,cid in ids):
            reason="large_conflict_player"
        elif not all(verified(eid,cid,mid) for eid,cid in ids):
            reason="player_identity_unconfirmed" if seasonal else "independent_identity_unconfirmed"
        else:
            rules[rule]+=1
            by_season[season]["matched"]+=1
            if seasonal:
                family = source_family(item["origins"][0])
                by_family[family]["matched_unique_primary_origin"] += 1
                orientation = "winner_p1" if str(m.winner_id)==str(m.player1_id) else "winner_p2"
                winner_counts[orientation]["matched"] += 1
                for eid, cid in ids:
                    matched_identity[method(eid, cid, mid)] += 1
                if item["key"] in recovered_keys:
                    id_route["id_pair_matched"] += 1
                    by_family[family]["id_pair_matched"] += 1
            try:
                incoming=source_statistics(r,winner_is_p1=str(m.winner_id)==str(m.player1_id))
                new,bad=additions(m.stats or {},incoming)
            except (ValueError, TypeError, OverflowError):
                rejects.append({"reason":"invalid_source_statistics","origins":item["origins"]})
                continue
            if bad:
                counts["conflict_matches"]+=1
                conflicts.update(bad)
                rejects.append({"reason":"conflict(field)","fields":sorted(bad),"origins":item["origins"]})
                major=large_conflict_fields(m.stats or {},incoming,bad)
                large={key.split("_", 1)[0] for key in major}
                if seasonal and major:
                    family = source_family(item["origins"][0])
                    direction, swap = major_conflict_diagnostics(m.stats or {}, incoming, major)
                    major_directions.update(direction)
                    major_by_family[family].update(direction)
                    by_family[family]["large_conflict_unique_primary_origin"] += 1
                    winner_counts[orientation]["large_conflicts"] += 1
                    swap_diagnostics[f"{orientation}:{rule}:{swap}"] += 1
                    sample_candidates.append(major_sample(m,incoming,major,family,orientation,rule,item["origins"]))
                    if any(k.endswith(("_service_points_won", "_service_points_won_n",
                                       "_service_points_total", "_service_points_total_n")) for k in major):
                        outcome = service_orientation_evidence(m, incoming)
                        service_evidence[f"{family}:{orientation}:{outcome}"] += 1
                for eid,cid in ids:
                    side="p1" if cid==str(m.player1_id) else "p2"
                    if side in large:
                        blocked[eid].add(mid)
                if large:
                    counts["large_conflict_matches"]+=1
                continue
            candidates.append((item,m,ids,season,rule,new))
            continue
        detail = {"reason":reason,"origins":item["origins"]}
        if seasonal and reason == "player_identity_unconfirmed":
            detail["identity_failure"] = explain(r, ids, mid)
        rejects.append(detail)
    for eid,matches in blocked.items():
        mapping=table[(namespace,eid)]
        table[(namespace,eid)]={**mapping,"status":"quarantine","evidence":{
            **mapping["evidence"],"large_conflict_matches":sorted(matches)}}
    blocked_canonical = {
        str(table[(namespace, eid)]["cdb_player_id"]) for eid in blocked
    } | held_canonical
    for item,m,ids,season,rule,new in candidates:
            mid=str(m.match_id)
            if any(eid in blocked or cid in blocked_canonical for eid,cid in ids):
                rejects.append({"reason":"large_conflict_player","origins":item["origins"]})
                continue
            if new:
                if seasonal and item["key"] in recovered_keys:
                    id_route["id_pair_staged_matches"] += 1
                    id_route["id_pair_new_stat_values"] += len(new)
                by_season[season]["new_stat_values"]+=len(new)
                selected.append({"schema":1,"policy":POLICY,"match_id":mid,"utc_year":m.scheduled_at.year,
                                 "prewrite_hash":_sha(_storage(m)),"source_stats_hash":_sha(m.stats or {}),
                                 "rule":rule,"additions":new,"origins":item["origins"]})
                fields.update(new.keys())
                groups.update(REGISTRY[k].report for k in new)
    for reject in rejects:
        by_season[Path(reject["origins"][0]["file"]).stem[-4:]]["quarantine"]+=1
        if seasonal and reject["reason"] == "player_identity_unconfirmed":
            for origin in reject["origins"]:
                family = source_family(origin)
                by_family[family]["identity_unconfirmed_rows"] += 1
                identity_failures[family][reject.get("identity_failure", "unresolved")] += 1
    counts.update({"matched":sum(rules.values()),"new_stat_values":sum(fields.values()),
                   "staged_matches":len(selected),"quarantined_matches":len(rejects)})
    counts.setdefault("conflict_matches",0)
    if seasonal:
        counts["player_identity_unconfirmed_rows"] = sum(len(e["origins"]) for e in rejects
                                                         if e["reason"] == "player_identity_unconfirmed")
    large_ids = set().union(*blocked.values())
    eligible_ids = {row["match_id"] for row in selected}
    if eligible_ids & large_ids:
        raise ValueError("large_conflict_match_escaped_quarantine")
    counts["quarantined_players"] = len(blocked_canonical)
    counts["quarantined_player_matches"] = sum(
        e["reason"] == "large_conflict_player" for e in rejects
    )
    counts["remaining_large_conflicts"] = 0
    counts["large_conflict_matches"] = len(large_ids)
    matched_count = counts["matched"]
    large_count = counts["large_conflict_matches"]
    report={"scope":wave,"counts":dict(counts),"cohort":dict(old_pool),"rules":dict(rules),
            "large_conflict_match_ratio": large_count / matched_count if matched_count else None,
            "quality_gate":wave_quality_gate(matched_count, large_count),
            "blocked_players":len(blocked_canonical),"by_season":dict(by_season),"new_fields":dict(fields),
            "new_groups":dict(groups),"conflict_fields":dict(conflicts),
            "quarantine_reasons":dict(Counter(e["reason"] for e in rejects)),
            "notation_diagnostics":{k:{"count":len(v),"examples":sorted(v)[:5]} for k,v in formats.items()},
            "score_diagnostics":{k:{"count":len(v),"examples":sorted(v)[:5]} for k,v in diagnostics.items()},
            "write_authorized":False,"production_mutated":False,"provider_requests":0}
    if seasonal:
        raw = counts["raw_rows"]
        source_inventory = [p for (pt, _), p in source_players.items() if pt == tour]
        profile_inventory = [p for (pt, _), p in profiles.items() if pt == tour]
        coverage = {"source_players":len(source_inventory),
                    "source_with_name_dob_country":sum(all(p.get(k) for k in ("name","dob","country")) for p in source_inventory),
                    "canonical_players_observed":sum(pt == tour for pt, _ in known),
                    "profiles":len(profile_inventory),
                    "profiles_with_dob":sum(bool(p.get("dob")) for p in profile_inventory),
                    "profiles_with_country":sum(bool(p.get("country")) for p in profile_inventory),
                    "profiles_with_names_dob_country":sum(all(p.get(k) for k in ("names","dob","country")) for p in profile_inventory),
                    "bio_external_candidates":sum(bool(v) for v in bio[0].values()),
                    "bio_unique_pairs":sum(len(v)==1 and bio[1][next(iter(v))]=={eid}
                                            for eid,v in bio[0].items()),
                    "verified_id_endpoints_for_missing_name_matches":len(cache),
                    "verified_id_endpoints":sum(bool(v) for v in cache.values())}
        # The four requested reasons plus an honest residual reconcile exactly
        # to the same existing raw-row rejection population. This never changes
        # the denominator, gate or quarantine reason.
        breakdown = {family:{reason:identity_failures[family][reason] for reason in IDENTITY_REASONS}
                     for family in sorted(by_family)}
        if any(sum(reasons.values()) != by_family[family]["identity_unconfirmed_rows"]
               for family,reasons in breakdown.items()):
            raise ValueError("identity_diagnostic_family_count_mismatch")
        if sum(sum(v.values()) for v in breakdown.values()) != counts["player_identity_unconfirmed_rows"]:
            raise ValueError("identity_diagnostic_total_count_mismatch")
        by_winner = {}
        for orientation in ("winner_p1","winner_p2"):
            n = winner_counts[orientation]["matched"]
            c = winner_counts[orientation]["large_conflicts"]
            by_winner[orientation] = {"matched":n,"large_conflicts":c,
                                     "large_conflict_ratio":c/n if n else None}
        if (sum(v["matched"] for v in by_winner.values()) != matched_count
                or sum(v["large_conflicts"] for v in by_winner.values()) != large_count):
            raise ValueError("winner_diagnostic_count_mismatch")
        samples, private_samples = select_major_conflict_samples(sample_candidates)
        report["private_major_conflict_samples"] = private_samples
        report.update({"quality_gate":season_quality_gate(counts),
                       "identity_unconfirmed_row_ratio":counts["player_identity_unconfirmed_rows"] / raw if raw else None,
                       "season_diagnostics":{"by_source_family":dict(by_family),
                                             "identity_evidence_scope":{"archive_years":[2016,2026],
                                                 "tour":tour,"source_files":len(evidence_paths),
                                                 "raw_rows":evidence_counts["raw_rows"],
                                                 "unique_source_rows":len(complete),
                                                 "rejected_source_groups":len(evidence_rejects),
                                                 "canonical_years":years,
                                                 "a_witness_matches":len({v[0] for ws in identity.witnesses.values() for v in ws}),
                                                 "profile_dob_is_independent_evidence":False},
                                             "identity_unconfirmed_by_family_and_reason":breakdown,
                                             "identity_reason_precedence":list(IDENTITY_REASONS),
                                             "missing_in_cdb_evidence_definition":"no observed canonical name/ID evidence; not proof of player absence",
                                             "major_conflicts_by_winner":by_winner,
                                             "major_conflict_sample_count":len(samples),
                                             "major_conflict_samples":samples,
                                             "major_field_direction":dict(major_directions),
                                             "major_field_direction_by_family":dict(major_by_family),
                                             "swap_counterfactual":dict(swap_diagnostics),
                                             "service_orientation_evidence":dict(service_evidence),
                                             "identity_profile_coverage":coverage,
                                             "id_pair_recovery":dict(id_route),
                                             "matched_player_sides_by_identity_method":dict(matched_identity)}})
    return selected,[table[k] for k in sorted(table)],rejects,report
