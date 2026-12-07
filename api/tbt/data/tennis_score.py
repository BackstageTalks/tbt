"""Winner-oriented tennis score evidence shared by source adapters."""
from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Score:
    sets: tuple
    retired: bool = False
    walkover: bool = False
    defaulted: bool = False
    match_tiebreaks: tuple = ()


def normalize_score(value, *, winner_first=True, termination=""):
    """Read CSV notation or structured (games, games, optional TB loser points)."""
    marks = {"RET": "retired", "RETIRED": "retired", "RETIREMENT": "retired",
             "W/O": "walkover", "WO": "walkover", "WALKOVER": "walkover",
             "DEF": "defaulted", "DEFAULT": "defaulted", "DEFAULTED": "defaulted"}
    status = marks.get(str(termination).strip().upper(), "")
    sets, super_sets = [], []
    if isinstance(value, str):
        entries = value.replace(",", " ").split()
    else:
        entries = value
    for entry in entries:
        if isinstance(entry, str):
            token = entry.upper().rstrip(".")
            if token in marks:
                if status and status != marks[token]:
                    raise ValueError("conflicting_termination")
                status = marks[token]
                continue
            bracket = token.startswith("[") and token.endswith("]")
            if bracket:
                token = token[1:-1]
            m = re.fullmatch(r"(\d{1,2})[-:](\d{1,2})(?:\((\d{1,2})\))?", token)
            if not m:
                m = re.fullmatch(r"(\d)(\d)(?:\((\d{1,2})\))?", token)
            if not m:
                raise ValueError("invalid_score_token")
            a,b = int(m[1]),int(m[2])
            tb = int(m[3]) if m[3] else None
            if bracket:
                if tb is not None or max(a,b)<10 or abs(a-b)<2:
                    raise ValueError("invalid_match_tiebreak")
                super_sets.append(len(sets))
        else:
            if len(entry) not in (2,3):
                raise ValueError("invalid_structured_set")
            a,b = entry[:2]
            tb = entry[2] if len(entry)==3 else None
            if any(type(n) is not int or n<0 for n in (a,b)):
                raise ValueError("invalid_games")
        if tb is not None and (type(tb) is not int or tb < 0 or {a,b} != {6,7}):
            raise ValueError("invalid_set_tiebreak")
        sets.append((a,b,tb) if winner_first else (b,a,tb))
    return Score(tuple(sets),status=="retired",status=="walkover",status=="defaulted",tuple(super_sets))


def same_sets(a,b):
    return (len(a.sets)==len(b.sets) and a.match_tiebreaks==b.match_tiebreaks and
            all(x[:2]==y[:2] and (x[2] is None or y[2] is None or x[2]==y[2])
                for x,y in zip(a.sets,b.sets)))


def complete(score,best_of):
    if best_of not in (3,5) or score.retired or score.walkover or score.defaulted:
        return False
    need=best_of//2+1
    wins=[0,0]
    for i,(a,b,_) in enumerate(score.sets):
        hi,lo=max(a,b),min(a,b)
        if max(wins)>=need:
            return False
        if i in score.match_tiebreaks:
            if wins != [need-1,need-1] or hi<10 or hi-lo<2:
                return False
        elif not (hi==6 and lo<=4 or hi==7 and lo in (5,6) or hi>7 and hi-lo==2):
            return False
        wins[int(b>a)]+=1
    return wins[0]==need


def plausible_retirement(score,best_of):
    if best_of not in (3,5) or not 1<=len(score.sets)<=best_of:
        return False
    wins=[0,0]
    for index,(a,b,_) in enumerate(score.sets):
        if max(wins)>=best_of//2+1:
            return False
        high,low=max(a,b),min(a,b)
        finished=(high==6 and low<=4 or high==7 and low in (5,6)
                  or high>7 and high-low==2)
        if finished:
            wins[int(b>a)]+=1
        elif index!=len(score.sets)-1 or (high>=6 and high-low>1):
            return False
    return max(wins)<best_of//2+1 and any(a+b for a,b,_ in score.sets)


def compare_evidence(row,match):
    """Return admission rule and diagnostic reason. Missing evidence stays unresolved."""
    try:
        score=normalize_score(row.get("score",""))
    except ValueError:
        return None,"unparsed_score"
    stats=match.stats or {}
    payload=match.provider_payload or {}
    term=payload.get("_tbt_termination") or {}
    status=normalize_score([],termination=term.get("reason") or match.status)
    if score.walkover or status.walkover or score.defaulted or status.defaulted:
        return None,"walkover_default"
    if score.retired!=status.retired:
        return None,"retirement_one_source"
    if not score.match_tiebreaks and score.sets and max(score.sets[-1][:2])>=10:
        # Unbracketed 10-8 can denote a long set or a match tiebreak. Only
        # explicit canonical match-tiebreak points can resolve this encoding.
        score=Score(score.sets,score.retired,score.walkover,score.defaulted,(len(score.sets)-1,))
    if score.retired and not plausible_retirement(score,int(row["best_of"])):
        return None,"incomplete_source_score"
    if not score.sets or (not score.retired and not complete(score,int(row["best_of"]))):
        return None,"incomplete_source_score"
    if not score.retired and str(match.status).lower() not in ("finished","completed"):
        return None,"canonical_status_incomplete"
    if match.best_of is not None and match.best_of != int(row["best_of"]):
        return None,"best_of_conflict"
    first=1 if str(match.player1_id)==str(match.winner_id) else 2
    sides=(first,3-first)
    n=len(score.sets)
    numeric=lambda v:type(v) in (float,int) and v>=0 and int(v)==v
    supplied=[]; disagreement=False
    inferred=False
    set_games={i:[stats.get(f"p{p}_set{i}_games") for p in sides] for i in range(1,6)}
    # Exactly one missing count per side can be solved from independently
    # stored side totals. The CSV never participates in the subtraction.
    if stats.get("total_sets")==n and not score.retired and not score.match_tiebreaks:
        for j,p in enumerate(sides):
            total=stats.get(f"p{p}_games_won")
            missing=[i for i in range(1,n+1) if set_games[i][j] is None]
            known=[set_games[i][j] for i in range(1,n+1) if set_games[i][j] is not None]
            if n>1 and len(missing)==1 and numeric(total) and all(numeric(v) for v in known):
                remaining=int(total)-sum(int(v) for v in known)
                if remaining<0:
                    return None,"aggregate_games_or_sets_differ"
                set_games[missing[0]][j]=remaining
                inferred=True
    for i in range(1,6):
        vals=set_games[i]
        for j,v in enumerate(vals):
            if v is not None and (not numeric(v) or i>n or v!=score.sets[i-1][j]):
                disagreement=True
        # A source TB's losing side is known from its oriented set score.
        # Check independent canonical TB points even when either game count
        # is NULL; never turn a contradiction into rule B admission.
        tb=None
        if i<=n and i-1 not in score.match_tiebreaks:
            a,b,source_tb=score.sets[i-1]
            if {a,b}=={6,7}:
                loser=int(a>b)
                tb=stats.get(f"p{sides[loser]}_set{i}_tiebreak_points")
                if tb is not None and not numeric(tb):
                    return None,"invalid_canonical_score"
                if tb is not None and source_tb is not None and tb!=source_tb:
                    return None,"tiebreak_points_differ"
        if all(numeric(v) for v in vals):
            # Keep structured canonical sets valid even if games disagree.
            supplied_tb=tb if i<=n and tuple(vals)==score.sets[i-1][:2] else None
            supplied.append((i,(int(vals[0]),int(vals[1]),int(supplied_tb) if supplied_tb is not None else None)))
    full=len(supplied)==n and [i for i,_ in supplied]==list(range(1,n+1))
    other=None
    if full:
        other=normalize_score([pair for _,pair in supplied],termination=term.get("reason") or match.status)
    # Some feeds store the deciding match tiebreak as one game and expose
    # its actual points separately. Both point totals must be witnessed.
    if score.match_tiebreaks:
        if not full or len(score.match_tiebreaks)!=1 or score.match_tiebreaks[0]!=n-1:
            return None,"match_tiebreak_unattested"
        games=[pair[:2] for _,pair in supplied]
        points=[stats.get(f"p{p}_set{n}_tiebreak_points") for p in sides]
        if (not all(numeric(v) for v in points) or tuple(points)!=score.sets[-1][:2]
                or games[-1] != (1,0) or not same_sets(
                    Score(tuple(pair for _,pair in supplied[:-1])), Score(score.sets[:-1]))):
            return None,"match_tiebreak_unattested"
        score=Score(score.sets[:-1]+((1,0,None),))
        disagreement=False
    if disagreement:
        if full and all((a,b)==(y,x) for (_, (a,b,_)),(x,y,_) in zip(supplied,score.sets)):
            return None,"orientation_reversed"
        return None,"games_differ"
    totals=[sum(s[j] for s in score.sets) for j in (0,1)]
    facts={"total_games":sum(totals),"total_sets":n}
    for j,p in enumerate(sides):
        facts[f"p{p}_games_won"]=totals[j]
        if not score.retired:
            facts[f"p{p}_sets_won"]=sum(s[j]>s[1-j] for s in score.sets)
    for k,v in facts.items():
        if stats.get(k) is not None and (not numeric(stats[k]) or stats[k]!=v):
            return None,"aggregate_games_or_sets_differ"
    # Independently oriented event-level periods are another canonical witness.
    from tbt.services.statistics_gapfill import event_id
    event=payload.get("event") if isinstance(payload.get("event"),dict) else payload
    home,away=event.get("homeTeam") or {},event.get("awayTeam") or {}
    hs,aws=event.get("homeScore") or {},event.get("awayScore") or {}
    if any(f"period{i}" in block for i in range(1,6) for block in (hs,aws)):
        if (not event_id(match) or str(event.get("id"))!=event_id(match)
                or {str(home.get("id")),str(away.get("id"))}!={str(match.player1_id),str(match.player2_id)}):
            return None,"canonical_period_orientation_unverified"
        periods=[]
        for i in range(1,6):
            a,b=hs.get(f"period{i}"),aws.get(f"period{i}")
            if a is None and b is None:
                continue
            if len(periods)!=i-1 or not all(numeric(v) for v in (a,b)):
                return None,"incomplete_canonical_periods"
            periods.append((int(a),int(b)))
        raw=normalize_score(periods,winner_first=str(home.get("id"))==str(match.winner_id))
        if not same_sets(raw,score) or (full and not same_sets(raw,other)):
            return None,"games_differ"
        full=True
        other=raw
    if full and same_sets(score,other):
        if score.retired and (stats.get("total_sets")!=n or not any(a+b for a,b,_ in score.sets)):
            return None,"retirement_without_complete_witness"
        if score.retired:
            return "C","retired_sets_agree"
        return "A",("exact_set_games_derived" if inferred else "exact_set_games")
    if full:
        return None,"tiebreak_points_differ"
    if score.retired:
        return None,"retirement_without_complete_witness"
    if stats.get("total_sets")!=n or stats.get("total_games")!=sum(totals):
        return None,"cdb_result_or_partial_score_only"
    games=[str(row.get(f"{side}_SvGms") or "") for side in ("w","l")]
    if not all(g.isdecimal() for g in games) or sum(map(int,games))!=sum(totals):
        return None,"service_games_total_unconfirmed"
    for side,source_side in zip(sides,("w","l")):
        for field,native in (("service_points_total","svpt"),("service_points_total_n","svpt"),
                             ("service_games_played_n","SvGms")):
            canonical=stats.get(f"p{side}_{field}")
            value=str(row.get(f"{source_side}_{native}") or "")
            if canonical is not None and (not value.isdecimal() or not numeric(canonical)
                                          or canonical!=int(value)):
                return None,"service_count_conflict"
    return "B","aggregate_and_service_games_agree"
