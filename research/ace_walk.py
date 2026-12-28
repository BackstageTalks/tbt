"""Read-only, pre-2026 walk-forward comparison of fixed ace estimators.

Use the repository Python environment with api/ on PYTHONPATH. No cache, model
fit, API, ledger, or mutable input is required. The opt-in is local to this CLI.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from hashlib import sha256
from itertools import groupby
import json
import math
from pathlib import Path
import sys

import numpy as np

from tbt.data.history_snapshot import _provider_event_id, _dt, _text_or_empty, _none_if_na, _validate_stats
from tbt.schemas import MatchRecord
from tbt.services import ace_selection as live

START_YEAR = 2018
STOP_YEAR = 2026  # Never open the historical confirmation/holdout partitions.
FIRST_SCORED = 2024
METHODS = ("production", "rate", "surface", "length", "recency", "venue", "overdispersed")


# Read only the fields used by this research. The normal canonical reader
# validates every unrelated historical stat and is unnecessarily expensive here.
# Identity collisions are quarantined conservatively; no fields are merged.
COUNT_KEYS = tuple(f"p{i}_{key}" for i in (1,2) for key in (
    "aces","service_points_total","service_points_total_n","return_points_total",
    "return_points_total_n","service_points_won_n","return_points_won_n"))
COLUMNS = ("match_id","tour","scheduled_at","player1_id","player2_id","surface",
           "tournament","tournament_id","tournament_level","round_name","winner_id",
           "status","best_of","indoor","stats_json","provider_context_json")


def _identity_keys(m):
    # A same-day pair can represent distinct real events; withholding all
    # ambiguous copies is stricter than guessing which feed row was correct.
    provider=_provider_event_id(m)
    canonical=m.provider_payload.get("_tbt_canonical_match_id") or m.match_id
    signature=(m.tour,m.scheduled_at.date(),tuple(sorted((m.player1_id,m.player2_id))),m.round_name.lower().strip())
    return {(0,m.match_id),(0,str(canonical)),(2,signature)} | ({(1,provider)} if provider else set())


def read_research_partition(path, year, expected_rows, audit):
    import pandas as pd
    frame=pd.read_parquet(path,columns=COLUMNS,engine="pyarrow")
    if len(frame)!=expected_rows:
        raise ValueError("incomplete partition")
    # Dates are normalized by the canonical helper before any prediction.
    records=[]
    keys=[]
    counts=Counter()
    for v in frame.itertuples(index=False,name=None):
        d=dict(zip(COLUMNS,v))
        when=_dt(d["scheduled_at"])
        if when.astimezone(timezone.utc).year!=year:
            raise ValueError("misdated partition")
        m_id,p1,p2=(_text_or_empty(d[k]) for k in ("match_id","player1_id","player2_id"))
        if not m_id or not p1 or not p2 or p1==p2:
            audit["quarantined"]+=1
            continue
        stats_raw=json.loads(d["stats_json"] or "{}")
        if not isinstance(stats_raw,dict):
            raise ValueError("invalid stats object")
        # Validate canonical count fields exactly, but never read unrelated
        # features into the research model.
        stats=_validate_stats({k:stats_raw[k] for k in COUNT_KEYS if k in stats_raw})
        ctx=json.loads(d["provider_context_json"] or "{}")
        if not isinstance(ctx,dict):
            raise ValueError("invalid identity evidence")
        ctx={k:ctx[k] for k in ("_tbt_canonical_match_id","_tbt_provider_event_id","provider_event_id","event_id","eventId","id","event") if k in ctx}
        row=MatchRecord(m_id,_text_or_empty(d["tour"]).lower(),when,p1,"",p2,"",
                        surface=_text_or_empty(d["surface"]) or "unknown",
                        tournament=_text_or_empty(d["tournament"]),
                        tournament_id=_text_or_empty(d["tournament_id"]),
                        tournament_level=_text_or_empty(d["tournament_level"]),
                        round_name=_text_or_empty(d["round_name"]),
                        winner_id=_text_or_empty(d["winner_id"]) or None,
                        status=_text_or_empty(d["status"]),best_of=_none_if_na(d["best_of"]),
                        indoor=_none_if_na(d["indoor"]),stats=stats,provider_payload=ctx)
        group=_identity_keys(row)
        counts.update(group);keys.append(group);records.append(row)
    safe=[m for m,group in zip(records,keys) if all(counts[k]==1 for k in group)]
    audit["quarantined"]+=len(records)-len(safe)
    audit["rows"]+=len(frame)
    return sorted(safe,key=lambda m:(m.scheduled_at,str(m.match_id)))


def historical_partitions(folder,audit):
    """Read only verified 2018–25 assets; never open a later Parquet."""
    raw=(folder/"history_manifest.json").read_bytes()
    audit["manifest_sha256"]=sha256(raw).hexdigest()
    years=json.loads(raw)["years"]
    bundle_raw=(folder/"_tbt_bundle_manifest.json").read_bytes()
    bundle=json.loads(bundle_raw)["files"]
    if bundle["history_manifest.json"]["sha256"] != sha256(raw).hexdigest() or bundle["history_manifest.json"]["bytes"] != len(raw):
        raise ValueError("unverified history inventory")
    audit["bundle_manifest_sha256"]=sha256(bundle_raw).hexdigest()
    known=set()
    for year in range(START_YEAR,STOP_YEAR):
        info=years[str(year)]
        name=f"history-{year}.parquet"
        if info["asset"]!=name:
            raise ValueError("unexpected historical asset")
        path=folder/name
        if (path.is_symlink() or path.stat().st_size!=info["bytes"] or bundle[name]["bytes"]!=info["bytes"]
                or bundle[name]["sha256"]!=info["sha256"] or sha256(path.read_bytes()).hexdigest()!=info["sha256"]):
            raise ValueError("historical digest mismatch")
        safe=read_research_partition(path,year,info["rows"],audit)
        audit["partitions"]+=1
        for m in safe:
            for tag,key in _identity_keys(m):
                if tag==2:  # Signature is explicitly within UTC day.
                    continue
                identity=(tag,key)
                if identity in known:
                    raise ValueError("identity occurs in multiple years")
                known.add(identity)
        print(f"verified year {year}: {len(safe)} rows, {audit['quarantined']} total withheld",file=sys.stderr,flush=True)
        yield from safe
        del safe

def category(match):
    level = str(match.tournament_level or "").lower()
    if "doubles" in f"{level} {match.tournament}".lower():
        return "Doubles"
    if "utr" in level:
        return "UTR"
    if "itf" in level or "future" in level:
        return "ITF"
    if "challenger" in level:
        return "Challenger"
    if "125" in level and match.tour == "wta":
        return "WTA125"
    if any(key in level for key in ("atp", "wta", "slam", "masters")):
        return "ATP" if match.tour == "atp" else "WTA"
    return "Other"


def court(match):
    surface = str(match.surface or "").strip().lower()
    if surface == "hard" and match.indoor is True:
        surface = "indoor_hard"
    return surface if surface in {"hard", "indoor_hard", "grass", "clay", "carpet"} else "unknown"


def exposure(stats, side, aces):
    """Accept only service points with consistent native count evidence."""
    values = []
    for key in (f"p{side}_service_points_total", f"p{side}_service_points_total_n",
                f"p{3-side}_return_points_total", f"p{3-side}_return_points_total_n"):
        if stats.get(key) is not None:
            values.append(stats[key])
    won = stats.get(f"p{side}_service_points_won_n")
    lost = stats.get(f"p{3-side}_return_points_won_n")
    if won is not None and lost is not None:
        values.append(won + lost)
    if not values or any(type(v) not in (int, float) or not math.isfinite(v) for v in values) or len(set(values)) != 1 or aces is None:
        return None
    n = values[0]
    return n if 12 <= n <= 500 and 0 <= aces <= n and float(n).is_integer() else None


class Totals:
    """Prior service counts with an optional fixed half-life in days."""
    __slots__ = ("aces", "points", "games", "at")

    def __init__(self):
        self.aces = self.points = self.games = 0.
        self.at = None

    def advance(self, day):
        if self.at is not None:
            if day < self.at:
                raise ValueError("time reversed")
            weight = 0.5 ** ((day - self.at) / 180)
            self.aces *= weight
            self.points *= weight
            self.games *= weight
        self.at = day
        return self

    def add(self, aces, points):
        self.aces += aces
        self.points += points
        self.games += 1

    def rate(self, center, strength):
        return (self.aces + strength * center) / (self.points + strength)

    def length(self, center, strength):
        return (self.points + strength * center) / (self.games + strength)


def expected_sets(probability, best_of):
    """Invert the best-of match probability for independent equal-strength sets."""
    lo, hi = 0., 1.
    for _ in range(24):
        p = (lo + hi) / 2
        q = 1 - p
        win = p**3 * (1 + 3*q + 6*q*q) if best_of == 5 else p*p * (1 + 2*q)
        if win < probability:
            lo = p
        else:
            hi = p
    v = p * q
    return 3 + 3*v + 6*v*v if best_of == 5 else 2 + 2*v


class Rates:
    """Estimate count = ace rate × expected service points, without current stats."""
    def __init__(self):
        self.all = defaultdict(Totals)
        self.recent = defaultdict(Totals)
        self.elo = defaultdict(lambda: 1500.)
        self.venues = defaultdict(Totals)
        self.this_year = defaultdict(Totals)
        self.year = None

    def begin(self, year):
        if self.year != year:
            for key, old in self.this_year.items():
                total = self.venues[key]
                total.points += old.points
                total.aces += old.aces
            self.this_year.clear()
            self.year = year

    def context(self, m):
        tour, surface = (m.tour, category(m)), court(m)
        fmt = 5 if m.best_of == 5 else 3
        event = str(m.tournament_id or "").strip()
        venue = (tour, surface, event) if event else None
        return tour, surface, fmt, venue

    def win(self, a, b):
        return 1 / (1 + 10 ** ((self.elo[b] - self.elo[a]) / 400.))

    def predict(self, m, player, opponent, baseline):
        # No odds are reconstructed. Elo uses only winners through yesterday.
        tour, surface, fmt, venue = self.context(m)
        base = self.all[tour, fmt]
        if base.games < 20 or self.all["serve", player].games < 6 or self.all["allow", opponent].games < 6:
            return [baseline] * 6, False
        default = .045 if m.tour == "wta" else .075
        center = base.rate(default, 2000)
        points = base.length(100 if fmt == 5 else 72, 30)
        on_court = self.all[tour, fmt, surface]
        court_rate = on_court.rate(center, 5000)
        court_points = on_court.length(points, 70)
        who, versus = ("serve", player), ("allow", opponent)
        factor = expected_sets(self.win(player, opponent), fmt) / (3.85 if fmt == 5 else 2.40)

        def estimate(table, local=False):
            def get(key):
                return table[key].advance(m.event_date.toordinal()) if table is self.recent else table[key]
            own, allowed = get(who), get(versus)
            rate = own.rate(center, 400)
            concede = allowed.rate(center, 1000)
            length = (own.length(points, 20) + allowed.length(points, 20)) / 2
            reference = center
            if local:
                reference = court_rate
                rate = get((who, surface)).rate(rate * court_rate / center, 1300)
                concede = get((versus, surface)).rate(concede * court_rate / center, 1800)
                length *= court_points / points
            return length * rate * (concede / reference) ** .5

        raw, local = estimate(self.all), estimate(self.all, True)
        decay = estimate(self.recent, True) * factor
        speed = 1.
        if venue is not None and venue in self.venues:
            speed = self.venues[venue].rate(court_rate, 12000) / court_rate
        adjusted = decay * max(.8, min(1.2, speed))
        return [max(0., min(100., x)) for x in (raw, local, local * factor, decay, adjusted, adjusted)], True

    def observe(self, m, actual, audit):
        tour, surface, fmt, venue = self.context(m)
        players = (m.player1_id, m.player2_id)
        if m.is_completed:
            a, b = players
            delta = 24 * ((m.winner_id == a) - self.win(a, b))
            self.elo[a] += delta
            self.elo[b] -= delta
        if not m.is_completed:
            return
        for i, aces in enumerate(actual):
            points = exposure(m.stats, i + 1, aces)
            if points is None:
                continue
            audit["native_player_exposures"] += 1
            self.all[tour, fmt].add(aces, points)
            self.all[tour, fmt, surface].add(aces, points)
            if venue:
                self.this_year[venue].add(aces, points)
            for key in (("serve", players[i]), ("allow", players[1-i])):
                for sub in (key, (key, surface)):
                    self.all[sub].add(aces, points)
                    self.recent[sub].advance(m.event_date.toordinal()).add(aces, points)


class Moments:
    """Exponentially weighted population moments, as in production calibration."""
    __slots__ = ("weight", "mean", "m2", "count", "when")

    def __init__(self):
        self.weight = self.mean = self.m2 = 0.
        self.count = 0
        self.when = None

    def _weight_at(self, now):
        if self.when is None:
            return 0.
        days = (now - self.when).total_seconds() / 86400
        if days < 0:
            raise ValueError("time reversed")
        return 0.5 ** (days / 120)

    def add(self, value, now):
        if value is None:
            return
        f = self._weight_at(now)
        w, m2 = self.weight * f, self.m2 * f
        delta = value - self.mean
        self.mean += delta / (w + 1.)
        self.m2 = m2 + delta * (value - self.mean)
        self.weight = w + 1.
        self.count += 1
        self.when = now

    def stats(self, now):
        if not self.count:
            return None, None, 0
        if not self._weight_at(now):
            return None, None, 0
        return self.mean, max(0., self.m2 / self.weight), self.count


def pav_points_fast(examples,min_bin=60):
    """Vectorized exact equivalent of production's sorted equal-count PAV."""
    if not examples:
        return []
    data=np.asarray(examples,dtype=float)
    data=data[(data[:,0]>=.5)&(data[:,0]<=1.)&np.isin(data[:,1],(0.,1.))]
    if not len(data):
        return []
    ordered=data[np.lexsort((data[:,1],data[:,0]))]
    size=max(20,int(min_bin))
    starts=list(range(0,len(ordered),size))
    if len(starts)>1 and len(ordered)-starts[-1]<max(15,int(min_bin)//3):
        starts.pop()
    ends=starts[1:]+[len(ordered)]
    wins=np.add.reduceat(ordered[:,1],starts)
    stack=[]
    for start,end,good in zip(starts,ends,wins):
        block=[int(end-start),int(good),float(ordered[start,0]),float(ordered[end-1,0])]
        stack.append(block)
        while len(stack)>1:
            a,b=stack[-2:]
            if (a[1]+2.)/(a[0]+4.) <= (b[1]+2.)/(b[0]+4.)+1e-12:
                break
            stack[-2:]=[[a[0]+b[0],a[1]+b[1],a[2],b[3]]]
    return [{"min_raw":round(a,4),"max_raw":round(b,4),
            "calibrated":round((w+2.)/(n+4.),4),"n":n} for n,w,a,b in stack]

class Projection:
    """Exact production weighted count formula, streaming past data only.

    The projection uses all non-excluded historical counts (including valid
    unilateral counts), as production _history_index does. Calibration examples
    are produced from the same strict prior-UTC-day cutoff, so the historical
    published calibrator's same-day training order is not represented as a
    proven exact published probability.
    """

    def __init__(self):
        self.moments = defaultdict(Moments)
        self.n = 0
        self.aces = 0.
        self.examples = []

    def project(self, player, opponent, m):
        now = m.scheduled_at
        surface = str(m.surface or "unknown").lower()
        fmt = m.best_of
        baseline = self.aces / self.n if self.n else 4.
        own_mean, own_var, own_n = self.moments[player, "own"].stats(now)
        if own_mean is None or own_n < 6:
            return None
        surf_mean, _, surf_n = self.moments[player, "own", "surface", surface].stats(now)
        if surface != "unknown" and surf_mean is not None and surf_n >= 4:
            own_mean = .75 * own_mean + .25 * surf_mean
        best_mean, _, best_n = self.moments[player, "own", "fmt", fmt].stats(now)
        if fmt and best_mean is not None and best_n >= 4:
            own_mean = .82 * own_mean + .18 * best_mean
        own_estimate = live._shrink(own_mean, own_n, baseline)
        allow_mean, allow_var, allow_n = self.moments[opponent, "allow"].stats(now)
        allowed_estimate = baseline if allow_mean is None else live._shrink(allow_mean, allow_n, baseline)
        weight = .30 * min(1., allow_n / 12.)
        own_var = float(own_var or 0.)
        allow_var = float(allow_var if allow_var is not None else own_var)
        return {
            "estimate": (1 - weight) * own_estimate + weight * allowed_estimate,
            "variance": max(0., (1 - weight) ** 2 * own_var + weight ** 2 * allow_var),
            "samples": own_n, "surface_samples": surf_n if surface != "unknown" else 0,
            "best_of_samples": best_n if fmt else 0,
            "opponent_allowance_samples": allow_n, "opponent_weight": weight,
        }

    def pair(self, m):
        a,b = str(m.player1_id), str(m.player2_id)
        return self.project(a,b,m), self.project(b,a,m)

    def calibration_example(self, pair, actual):
        a,b = actual
        if a is None or b is None or a == b or not all(pair):
            return
        left,right = pair
        conf,_,_,gap = live._predictive_confidence("aces", left, right)
        if gap >= .85:
            self.examples.append((max(.5,min(.99,conf)), int((a > b) == (left["estimate"] > right["estimate"]))))

    def observe(self, m, actual):
        surface = str(m.surface or "unknown").lower()
        for i, player in enumerate((str(m.player1_id),str(m.player2_id))):
            if actual[i] is not None:
                self.aces += actual[i]
                self.n += 1
            for field,value in (("own",actual[i]),("allow",actual[1-i])):
                if value is not None:
                    for key in ((player,field),(player,field,"surface",surface),(player,field,"fmt",m.best_of)):
                        self.moments[key].add(value,m.scheduled_at)

    def calibration(self):
        split = int(len(self.examples) * .70)
        if split < 80 or len(self.examples) - split < 30:
            return {}
        points = pav_points_fast(self.examples[:split])
        if not points:
            return {}
        valid = np.array(self.examples[split:])
        raw,y = valid[:,0],valid[:,1]
        bins = np.searchsorted([p["max_raw"] + 1e-12 for p in points],raw)
        mapped=np.take([p["calibrated"] for p in points],bins,mode="clip")
        gain=np.mean((np.minimum(raw,mapped)-y)**2-(raw-y)**2)
        return {"aces":{"applied":True,"points":pav_points_fast(self.examples)}} if gain <= .0025 else {}


def actuals(m):
    return tuple(live._number(m.stats.get(f"p{i}_aces")) for i in (1, 2))


def replay(history, audit, first=FIRST_SCORED):
    live_state, rates = Projection(), Rates()
    last_day = None
    for day, group in groupby(history,key=lambda m:m.scheduled_at.astimezone(timezone.utc).date()):
        if day.year < START_YEAR or day.year >= STOP_YEAR:
            raise ValueError("history outside frozen 2018–2025 range")
        if last_day is not None and day <= last_day:
            raise ValueError("history must be strictly chronological")
        last_day = day
        rates.begin(day.year)
        rows=[m for m in group if str(m.status).lower().strip() not in live.EXCLUDED_STATUSES]
        calibration=live_state.calibration() if day.year >= first else None
        later=[]
        for m in rows:
            actual=actuals(m)
            pair=live_state.pair(m) if None not in actual and actual[0]!=actual[1] or day.year>=first else (None,None)
            later.append((m,actual,pair))
            if day.year < first:
                continue
            audit["scored_window_matches"] += 1
            if (not m.is_completed or None in actual or not all(v.is_integer() and v <= 100 for v in actual)
                    or category(m) == "Doubles"):
                continue
            audit["finished_with_both_counts"] += 1
            if not all(pair):
                continue
            audit["paired_matches"] += 1
            means, reliable = [],[]
            players=(str(m.player1_id),str(m.player2_id))
            for i, estimate in enumerate(pair):
                base=round(estimate["estimate"],2)
                candidates, covered=rates.predict(m,players[i],players[1-i],base)
                means.append([base,*candidates])
                reliable.append(covered)
                audit["native_player_prior_covered"] += covered
            conf,_,_,_=live._predictive_confidence("aces",*pair)
            conf=round(max(.5,min(.93,live._apply_empirical_calibration("aces",conf,calibration))),4)
            p=conf if pair[0]["estimate"]>pair[1]["estimate"] else 1-conf
            # Keep candidate probability method explicit; do not reuse a calibrator
            # learned on baseline for a different predictor. Candidate normal
            # uses the same evidence weight and predictive variance rule.
            most=[p]
            for j in range(1,len(METHODS)):
                left,right=(dict(pair[i],estimate=means[i][j]) for i in (0,1))
                q,_,_,_=live._predictive_confidence("aces",left,right)
                q=max(.5,min(.93,q))
                most.append(q if left["estimate"]>right["estimate"] else 1-q if left["estimate"]<right["estimate"] else .5)
            yield day,category(m),court(m),m.tour,actual,means,most,reliable
        # No same-day outcomes may contribute to a forecast of the same day.
        for m,actual,pair in later:
            live_state.calibration_example(pair,actual)
            live_state.observe(m,actual)
            rates.observe(m,actual,audit)

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--offline-ace-study", action="store_true")
    parser.add_argument("--history", type=Path)
    args = parser.parse_args(argv)
    if not args.offline_ace_study:
        return
    if not args.history:
        parser.error("--history is required for the offline study")
    from ace_assessment import assess
    audit = Counter()
    result = assess(replay(historical_partitions(args.history, audit), audit))
    print(json.dumps({"audit": dict(audit), **result}, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
