"""Evaluate Sackmann pilot waves against a manifest-verified canonical snapshot."""
from collections import Counter, defaultdict
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from tbt.data.tennis_score import compare_evidence, normalize_score, same_sets
from tbt.data.player_identity import normalize_player_name
from tbt.services.statistics_gapfill import identity_quarantined


def independent(witnesses, excluded):
    remaining=[w for w in witnesses if w[0]!=excluded]
    if len(remaining)<2:
        return False
    return any(x[1]!=y[1] and x[2]!=y[2] and x[3]!=y[3]
               for i,x in enumerate(remaining) for y in remaining[i+1:])


def large_conflict_sides(existing, incoming, conflicts):
    """Identify the server from canonical p1/p2 fields, regardless of winner."""
    sides = set()
    for key in conflicts:
        side, field = key.split("_", 1)
        if existing.get(key) is None or incoming.get(key) is None:
            continue
        if field not in {"aces","double_faults","service_points_won","service_points_total",
                         "service_points_won_n","service_points_total_n"}:
            continue
        if type(existing[key]) not in (float,int):
            sides.add(side)
            continue
        old, new = (Decimal(str(stats[key])) for stats in (existing, incoming))
        if not old.is_finite() or not new.is_finite():
            sides.add(side)
            continue
        if field in {"aces", "double_faults"}:
            limit = 2
        elif field == "service_points_won":
            limit = Decimal("0.05")
        elif field in {"service_points_total", "service_points_won_n", "service_points_total_n"}:
            limit = abs(old) * Decimal("0.05")
        if abs(old - new) > limit:
            sides.add(side)
    return sides


def wave_quality_gate(matched, large_conflicts):
    """Measure major conflicts before excluding them; minor conflicts do not count."""
    if not 0 <= large_conflicts <= matched:
        raise ValueError("invalid_wave_conflict_counts")
    # The reviewed 3% ceiling is exclusive and uses pre-quarantine counts.
    return matched > 0 and 100 * large_conflicts < 3 * matched


def pilot_plan(root,history,paths,manifest,existing,wave):
    from cdb_sackmann_csv_stage import (
        read_sources, round_key, canonical_score, source_score, source_statistics,
        additions, POLICY, REGISTRY, relevant_years, held_canonical_ids,
    )
    from tbt.data.history_snapshot import load_partitions
    from recover_cdb_opponent_service_rates import _sha,_storage

    clean,rejects,counts=read_sources(root,paths,manifest)
    pairs=defaultdict(list)
    dates={}
    for item in clean:
        r=item["row"]
        key=tuple(sorted(normalize_player_name(r[k]) for k in ("winner_name","loser_name")))
        pairs[key]
        dates[r["tourney_date"]]=date.fromisoformat(r["tourney_date"])
    for year in relevant_years(history,paths):
        for m in load_partitions(history,years=[year]):
            if str(m.tour).lower()!="wta":
                continue
            key=tuple(sorted((normalize_player_name(m.player1_name),normalize_player_name(m.player2_name))))
            if key in pairs:
                pairs[key].append(m)

    witnesses=defaultdict(list)
    links=defaultdict(set)
    reverse=defaultdict(set)
    evaluated=[]
    diagnostics=defaultdict(list)
    formats=defaultdict(list)
    old_pool=Counter()
    for item in clean:
        r=item["row"]
        w,l=(normalize_player_name(r[k]) for k in ("winner_name","loser_name"))
        start=dates[r["tourney_date"]]
        end=start+timedelta(days=21 if r.get("tourney_level")=="G" else 14)
        pool=[m for m in pairs[tuple(sorted((w,l)))]
              if start<=m.scheduled_at.date()<=end and round_key(m.round_name)==round_key(r["round"])]
        oriented=[]
        for m in pool:
            if str(m.winner_id) not in (str(m.player1_id),str(m.player2_id)):
                continue
            names=(normalize_player_name(m.player1_name),normalize_player_name(m.player2_name))
            if str(m.winner_id)!=str(m.player1_id):
                names=names[::-1]
            if names==(w,l):
                oriented.append(m)
        if len(oriented)!=1:
            reason="multiple_cdb_candidates" if oriented else "missing_in_cdb"
            rejects.append({"reason":reason,"origins":item["origins"]})
            continue
        m=oriented[0]
        old_pool["unique_oriented"]+=1
        winning=str(m.winner_id)
        losing=str(m.player2_id if winning==str(m.player1_id) else m.player1_id)
        ids=[(str(r["winner_id"]),winning),(str(r["loser_id"]),losing)]
        old=source_score(r)
        old_witness=canonical_score(m)
        if old_witness and winning!=str(m.player1_id):
            old_witness=tuple((b,a) for a,b in old_witness)
        old_exact=bool(old and old_witness==old and m.best_of==int(r["best_of"]))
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
        if rule=="A" and len(pool)==1 and not identity_quarantined(m):
            for (external,canonical),(opponent,other) in (ids,ids[::-1]):
                witnesses[(external,canonical)].append((str(m.match_id),r["tourney_id"],opponent,other))
                links[external].add(canonical)
                reverse[canonical].add(external)
        evaluated.append((item,m,ids,old_exact,rule,reason,len(pool)))

    table={(e["source"],str(e["external_player_id"])):e for e in existing}
    if len(table)!=len(existing):
        raise ValueError("duplicate_existing_mapping")
    from cdb_sackmann_csv_stage import read_players
    source_players=read_players(root,manifest)
    canonical_owners=defaultdict(set)
    held_canonical=held_canonical_ids(table.values())
    for (source,eid),e in table.items():
        if source=="sackmann:wta" and e["status"]=="confirmed":
            canonical_owners[str(e["cdb_player_id"])].add(eid)
    def verified(eid,cid,target):
        if cid in held_canonical:
            return False
        prev=table.get(("sackmann:wta",eid))
        if prev and prev["status"]=="quarantine" and prev.get("evidence",{}).get("large_conflict_matches"):
            return False
        if prev and prev["status"]=="confirmed" and str(prev["cdb_player_id"])!=cid:
            return False
        if prev and prev["status"]=="confirmed" and prev.get("evidence",{}).get("method")=="exact_normalized_name_and_dob":
            return not (links[eid]-{cid} or reverse[cid]-{eid} or canonical_owners[cid]-{eid})
        return (links[eid]=={cid} and reverse[cid]=={eid}
                and not (canonical_owners[cid]-{eid}) and independent(witnesses[(eid,cid)],target))

    for (eid,cid),observed in witnesses.items():
        if verified(eid,cid,None):
            k=("sackmann:wta",eid)
            if k not in table or table[k]["status"]!="confirmed":
                table[k]={"source":k[0],"external_player_id":eid,"cdb_player_id":cid,"status":"confirmed",
                          "evidence":{"method":"independent_match_history","source_player":source_players.get(("wta",eid),{}),
                                      "matches":sorted(set(observed))}}
    if wave=="pilot-original":
        # Rows without a target belong to the expanded/remainder cohort only.
        rejects=[]
    selected=[]
    target_counts=Counter(str(m.match_id) for _,m,*_ in evaluated)
    rules=Counter()
    by_season=defaultdict(Counter)
    fields,groups,conflicts=Counter(),Counter(),Counter()
    blocked=defaultdict(set)
    candidates=[]
    for item,m,ids,old_exact,rule,reason,pool_size in evaluated:
        mid=str(m.match_id)
        r=item["row"]
        season=Path(item["origins"][0]["file"]).stem[-4:]
        if old_exact!=(wave=="pilot-original"):
            continue
        if not rule or (wave=="pilot-original" and rule!="A"):
            pass
        elif identity_quarantined(m) or pool_size!=1 or target_counts[mid]!=1:
            reason="canonical_identity_ambiguous"
        elif any(cid in held_canonical for _,cid in ids):
            reason="large_conflict_player"
        elif not all(verified(eid,cid,mid) for eid,cid in ids):
            reason="independent_identity_unconfirmed"
        else:
            rules[rule]+=1
            by_season[season]["matched"]+=1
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
                large=large_conflict_sides(m.stats or {},incoming,bad)
                for eid,cid in ids:
                    side="p1" if cid==str(m.player1_id) else "p2"
                    if side in large:
                        blocked[eid].add(mid)
                if large:
                    counts["large_conflict_matches"]+=1
                continue
            candidates.append((item,m,ids,season,rule,new))
            continue
        rejects.append({"reason":reason,"origins":item["origins"]})
    for eid,matches in blocked.items():
        mapping=table[("sackmann:wta",eid)]
        table[("sackmann:wta",eid)]={**mapping,"status":"quarantine","evidence":{
            **mapping["evidence"],"large_conflict_matches":sorted(matches)}}
    blocked_canonical = {
        str(table[("sackmann:wta", eid)]["cdb_player_id"]) for eid in blocked
    } | held_canonical
    for item,m,ids,season,rule,new in candidates:
            mid=str(m.match_id)
            if any(eid in blocked or cid in blocked_canonical for eid,cid in ids):
                rejects.append({"reason":"large_conflict_player","origins":item["origins"]})
                continue
            if new:
                by_season[season]["new_stat_values"]+=len(new)
                selected.append({"schema":1,"policy":POLICY,"match_id":mid,"utc_year":m.scheduled_at.year,
                                 "prewrite_hash":_sha(_storage(m)),"source_stats_hash":_sha(m.stats or {}),
                                 "rule":rule,"additions":new,"origins":item["origins"]})
                fields.update(new.keys())
                groups.update(REGISTRY[k].report for k in new)
    for reject in rejects:
        by_season[Path(reject["origins"][0]["file"]).stem[-4:]]["quarantine"]+=1
    counts.update({"matched":sum(rules.values()),"new_stat_values":sum(fields.values()),
                   "staged_matches":len(selected),"quarantined_matches":len(rejects)})
    counts.setdefault("conflict_matches",0)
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
    return selected,[table[k] for k in sorted(table)],rejects,report
