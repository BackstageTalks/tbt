"""Read-only breakpoint-feature diagnostic; no provider/model/CDB writes.
Run manually with a clean, pinned source checkout, a local immutable CDB
release, a trusted frozen champion feature JSON, and a fresh scratch --out.
No artifact pickle is loaded. A positive diagnostic never starts a pilot.
Missing production contract, canonical snapshot or required auxiliary asset bytes
is a HOLD, not a result.
"""
from __future__ import annotations
from collections import Counter, defaultdict, deque
from datetime import datetime, timezone
import argparse, hashlib, json, math, os, re, stat, sys, tempfile
from pathlib import Path
import numpy as np
import pandas as pd
import bp_holdout_aux as auxiliary

BASE = "bd15c662a7271e7f51f5f85aa1b33bd59cd8bcdb"
EXTRAS = ["bp_faced_mean_diff", "bp_created_mean_diff", "bp_saved_mean_diff"]
TRAIN_START = "2024-01-01"
CAL_START = "2025-07-01"
TEST_START = "2026-01-01"
TEST_END = "2026-12-25"
MIN_HISTORY = 5
WINDOW = 20
MIN_COUNTS = (1000, 300, 400)
MIN_WEEKS = 20
BOOTSTRAP = 2000
SEED = 260125


def count(s, k):
    v = s.get(k)
    if type(v) not in (int, float) or not math.isfinite(v) or v < 0 or int(v) != v:
        return None
    return int(v)


def observed(s):
    """Own faced, opponent faced (created), own saved; zero is meaningful."""
    f = [count(s, f"p{i}_break_point_serve_win_total_n") for i in (1, 2)]
    keys = [f"p{i}_break_point_serve_win_won_n" for i in (1, 2)]
    w = [count(s, k) for k in keys]
    if None in f: return False, None
    # Explicit malformed numerators are never treated as missing or imputed.
    if any(s.get(k) is not None and wn is None for k,wn in zip(keys,w)):
        return True, None
    # Zero faced proves zero saved only when numerator is absent or genuine null.
    w = [0 if fn == 0 and wn is None else wn for fn, wn in zip(f, w)]
    if any(wn is None or wn > fn for fn, wn in zip(f, w)): return True, None
    # When redundant created totals / converted counts exist, they must agree.
    for j in (0, 1):
        for suffix, expected in (("break_point_return_win_total_n", f[1-j]),
                                 ("break_point_return_win_won_n", f[1-j]-w[1-j])):
            k = f"p{j+1}_{suffix}"
            if k in s and s[k] is not None and count(s, k) != expected: return True, None
    return True, [(f[0], f[1], w[0]), (f[1], f[0], w[1])]


def group(m):
    t = m.tour.lower().strip()
    l = str(m.tournament_level or "").lower().strip()
    if "challenger" in t or "challenger" in l or l == "wta 125": return "Challenger"  # WTA 125 analogous tier
    if "itf" in t or "itf" in l or "futures" in l: return "ITF"
    if t in ("atp", "wta") and any(k in l for k in ("atp", "wta", "grand slam", "masters", "slam")):
        return "ATP/WTA"
    return "UNKNOWN"


def historical_rows(matches, orient):
    """Never use current-day observations. Retain all finished matches in chronological replay."""
    state = defaultdict(lambda: deque(maxlen=WINDOW))
    data = []
    matches = sorted((m for m in matches if m.is_completed), key=lambda m: (m.scheduled_at, m.match_id))
    if len({m.match_id for m in matches}) != len(matches): raise ValueError("duplicate IDs")
    from itertools import groupby
    for date, daily in groupby(matches, key=lambda m: m.scheduled_at.astimezone(timezone.utc).date()):
        batch = list(daily)
        for m in batch:
            oriented, y = orient(m)
            key = lambda p: (m.tour.lower(), str(p))
            a,b = [state[key(p)] for p in (oriented.player1_id, oriented.player2_id)]
            x = np.mean(a, axis=0)-np.mean(b, axis=0) if min(len(a),len(b)) >= MIN_HISTORY else [np.nan]*3
            totals, complete = observed(m.stats or {})
            data.append(dict(match_id=m.match_id, audit_target=y, date=str(date), raw_tour=m.tour, segment=group(m),
                             totals_present=totals, oriented_complete=complete is not None,
                             prior_complete=min(len(a),len(b)) >= MIN_HISTORY, **dict(zip(EXTRAS,x))))
        for m in batch:
            _, complete = observed(m.stats or {})
            if complete is not None:
                for p, values in zip((m.player1_id,m.player2_id), complete):
                    state[(m.tour.lower(),str(p))].append(values)
    return pd.DataFrame(data)


def probability_bins(p):
    """Integer-bin contract shared by ECE, reliability buckets and bootstrap."""
    p=np.asarray(p,dtype=float)
    return np.minimum((p*10).astype(int),9)


def probability_inputs(p,y):
    p=np.asarray(p,dtype=float); y=np.asarray(y)
    if (p.ndim!=1 or y.shape!=p.shape or not np.isfinite(p).all()
            or np.any((p<0)|(p>1)) or not np.isin(y,[0,1]).all()):
        raise ValueError("invalid paired probabilities/targets")
    return np.clip(p,1e-8,1-1e-8),y.astype(int)


def scores(p,y):
    p,y=probability_inputs(p,y)
    if len(p)==0:return None
    bins=probability_bins(p)
    ece=sum(abs(float((p[bins==i]-y[bins==i]).sum())) for i in range(10))/len(p)
    return dict(n=len(p),ece10=float(ece),logloss=float(np.mean(-y*np.log(p)-(1-y)*np.log(1-p))),
                brier=float(np.mean((p-y)**2)), calibration=[
                dict(lo=i/10,hi=(i+1)/10,n=int(mask.sum()),pred=float(p[mask].mean()),actual=float(y[mask].mean()))
                for i in range(10) if (mask := (bins==i)).any()])


def week_ci(g):
    """Paired week block bootstrap of incremental log-loss (candidate - baseline)."""
    if len(g)==0:return None
    p,y=probability_inputs(g.baseline.to_numpy(),g.target.to_numpy());q,_=probability_inputs(g.candidate.to_numpy(),y)
    base_bins,cand_bins=probability_bins(p),probability_bins(q)
    d=-y*np.log(q/p)-(1-y)*np.log((1-q)/(1-p))
    week=pd.to_datetime(g.date).dt.to_period("W-SUN")
    unique=np.unique(week.to_numpy()); idx={k:i for i,k in enumerate(unique)}
    a=np.zeros((len(unique),23))
    for k,dp,base,cand,label,b_bin,c_bin in zip(week,d,p,q,y,base_bins,cand_bins):
        row=a[idx[k]]
        row[0]+=dp;row[1]+=1;row[2]+=(cand-label)**2-(base-label)**2
        row[3+b_bin]+=base-label
        row[13+c_bin]+=cand-label
    rng=np.random.default_rng(SEED)
    sample=rng.integers(0,len(a),size=(BOOTSTRAP,len(a)))
    v=a[sample].sum(axis=1)
    ci=lambda x:[float(k) for k in np.quantile(x,[.025,.975])]
    ece_d=(np.abs(v[:,13:23]).sum(axis=1)-np.abs(v[:,3:13]).sum(axis=1))/v[:,1]
    allv=a.sum(axis=0)
    return dict(weeks=len(a),delta=float(d.mean()),ci95=ci(v[:,0]/v[:,1]),
                brier_delta=float(allv[2]/allv[1]),brier_ci95=ci(v[:,2]/v[:,1]),
                ece10_delta=float((np.abs(allv[13:23]).sum()-np.abs(allv[3:13]).sum())/allv[1]),ece10_ci95=ci(ece_d))


def report_group(g):
    result={}
    for label, h in [("totals_present",g[g.totals_present]), ("totals_missing",g[~g.totals_present])]:
        result[label]={"baseline":scores(h.baseline,h.target),"candidate":scores(h.candidate,h.target),"paired":week_ci(h)}
    return result


def eligible(df):
    return df[df.prior_complete].copy()


def partitions(df):
    d=df.date
    return (df[(d>=TRAIN_START)&(d<CAL_START)],df[(d>=CAL_START)&(d<TEST_START)],df[(d>=TEST_START)&(d<TEST_END)])


def gates(reports, sizes):
    verdict={}
    for g in ("ATP/WTA","Challenger","ITF"):
        r=reports[g]["totals_present"]; n=sizes[g]; p=r["paired"]
        if any(v<limit for v,limit in zip(n,MIN_COUNTS)) or not p or p["weeks"]<MIN_WEEKS:
            verdict[g]="INSUFFICIENT_COVERAGE"
        elif p["ci95"][1] < -.001 and r["candidate"]["brier"] <= r["baseline"]["brier"] and p["ece10_ci95"][1] <= .01:
            verdict[g]="POSITIVE_DIAGNOSTIC_ONLY"
        elif p["ci95"][0] >= 0:
            verdict[g]="NO_GAIN"
        else: verdict[g]="INCONCLUSIVE"
    return verdict



def validate_paths(source, history, contract, out, auxiliary_dir=None):
    if Path(out).is_symlink():
        raise ValueError("report path cannot be a symbolic link")
    source, history, contract, out = [Path(p).resolve() for p in (source,history,contract,out)]
    if (source == history or source in history.parents or history in source.parents
            or out == contract or out == source or out == history
            or source in out.parents or history in out.parents):
        raise ValueError("report must be outside source checkout, history and frozen contract")
    # Reject symlinks, and never replace an existing report/model/other input.
    if out.exists():
        raise ValueError("report path already exists; choose a fresh scratch path")
    if auxiliary_dir is not None:
        aux=Path(auxiliary_dir).resolve()
        if (aux in (source,history,out) or source in aux.parents or history in aux.parents
                or aux in source.parents or aux in history.parents or aux in out.parents):
            raise ValueError("auxiliary inputs, CDB, source and report must be disjoint; HOLD")


def validate_contract(contract, known_features=None):
    must={"artifact_sha256","feature_names","excluded_features","independent_serve_return",
          "independent_direct_rates","point_weighted_quality","objective"}
    flags=("independent_serve_return","independent_direct_rates","point_weighted_quality")
    if (not isinstance(contract,dict) or not must<=contract.keys()
            or not isinstance(contract["artifact_sha256"],str)
            or not re.fullmatch(r"[a-fA-F0-9]{64}",contract["artifact_sha256"])
            or any(type(contract[k]) is not bool for k in flags)
            or contract["objective"] not in ("accuracy","log_loss")):
        raise ValueError("missing or invalid frozen production feature semantics; HOLD")
    names=contract["feature_names"]; masked=contract["excluded_features"]
    if (not isinstance(names,list) or not names or not isinstance(masked,list)
            or any(not isinstance(k,str) or not k for k in names+masked)
            or len(set(names))!=len(names) or len(set(masked))!=len(masked)
            or set(names+masked)&set(EXTRAS)
            or known_features is not None and not set(names+masked)<=set(known_features)):
        raise ValueError("invalid or contaminated production feature contract; HOLD")
    return contract



def read_contract_document(path,expected_sha256=None):
    raw=Path(path).read_bytes()
    doc=json.loads(raw,object_pairs_hook=unique_json_pairs)
    envelope=doc if isinstance(doc,dict) and "contract_fields" in doc else None
    if envelope is not None or expected_sha256 is not None:
        if (not isinstance(expected_sha256,str) or not re.fullmatch(r"[a-f0-9]{64}",expected_sha256)
                or hashlib.sha256(raw).hexdigest()!=expected_sha256):
            raise ValueError("trusted frozen contract digest missing or different; HOLD")
    return raw,envelope,validate_contract(envelope["contract_fields"] if envelope else doc)

def validate_source(source):
    import subprocess
    def git(*args):
        return subprocess.check_output(["git","-C",str(source),*args],text=True).strip()
    if Path(git("rev-parse","--show-toplevel")).resolve()!=Path(source).resolve() or git("rev-parse","HEAD")!=BASE or git("status","--porcelain","--untracked-files=all"):
        raise ValueError("wrong or non-clean pinned source checkout; HOLD")



# Exact public writer schema (history_snapshot.SNAPSHOT_SCHEMA_VERSION == 2).
TEXT_COLUMNS = {"match_id","tour","player1_id","player1_name","player2_id","player2_name",
                "surface","tournament","tournament_id","tournament_level","round_name",
                "winner_id","status","stats_json","provider_context_json"}
NUMERIC_COLUMNS = {"player1_rank","player2_rank","best_of"}
SNAPSHOT_COLUMNS = TEXT_COLUMNS | NUMERIC_COLUMNS | {"scheduled_at","indoor"}


def unique_json_pairs(items):
    result={}
    for key,value in items:
        if key in result: raise ValueError("duplicate manifest key; HOLD")
        result[key]=value
    return result


def file_token(path):
    if path.is_symlink(): raise ValueError("symbolic snapshot file; HOLD")
    st=path.stat()
    if not stat.S_ISREG(st.st_mode): raise ValueError("nonregular snapshot file; HOLD")
    return (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)


def file_digest(path, destination=None):
    """Stream bytes to a new scratch file; reject any source mutation."""
    before=file_token(path)
    digest=hashlib.sha256(); size=0
    with path.open("rb") as source:
        st=os.fstat(source.fileno())
        if (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)!=before:
            raise ValueError("snapshot changed before read; HOLD")
        if destination is None:
            out=None
        else:
            out=destination.open("xb")
        try:
            while chunk:=source.read(1024*1024):
                digest.update(chunk);size+=len(chunk)
                if out is not None:out.write(chunk)
        finally:
            if out is not None:out.close()
        st=os.fstat(source.fileno())
        if (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_ctime_ns)!=before:
            raise ValueError("snapshot changed during read; HOLD")
    if file_token(path)!=before or size!=before[2]:
        raise ValueError("snapshot changed during read; HOLD")
    return digest.hexdigest(),size,before


def manifest_entries(directory):
    manifest=directory/"history_manifest.json"
    token=file_token(manifest)
    raw=manifest.read_bytes()
    if file_token(manifest)!=token:raise ValueError("manifest changed; HOLD")
    value=json.loads(raw,object_pairs_hook=unique_json_pairs)
    if (not isinstance(value,dict) or type(value.get("manifest_schema_version")) is not int
            or value["manifest_schema_version"]!=1 or type(value.get("partition_schema_version")) is not int
            or value["partition_schema_version"]!=2 or not isinstance(value.get("years"),dict)
            or not value["years"]):
        raise ValueError("invalid history manifest schema; HOLD")
    entries={}
    for key,entry in value["years"].items():
        if (not isinstance(key,str) or not re.fullmatch(r"(?:19|20)[0-9]{2}",key)
                or not isinstance(entry,dict)):
            raise ValueError("invalid manifest year entry; HOLD")
        year=int(key);asset=f"history-{year:04d}.parquet"
        if (entry.get("asset")!=asset or type(entry.get("year")) is not int or entry["year"]!=year
                or type(entry.get("snapshot_schema_version")) is not int or entry["snapshot_schema_version"]!=2
                or any(type(entry.get(k)) is not int or entry[k]<=0 for k in ("bytes","rows"))
                or not isinstance(entry.get("sha256"),str) or not re.fullmatch(r"[a-f0-9]{64}",entry["sha256"])):
            raise ValueError("invalid manifest partition evidence; HOLD")
        stamps=[]
        for k in ("history_start","history_end"):
            if not isinstance(entry.get(k),str): raise ValueError("missing partition time witness; HOLD")
            dt=datetime.fromisoformat(entry[k].replace("Z","+00:00"))
            if dt.tzinfo is None or dt.astimezone(timezone.utc).year!=year:
                raise ValueError("invalid partition time witness; HOLD")
            stamps.append(dt.astimezone(timezone.utc))
        if stamps[0]>stamps[1]:raise ValueError("invalid partition time range; HOLD")
        entries[year]={**entry,"bounds":tuple(stamps)}
    check_inventory(directory,entries)
    return raw,token,entries


def check_inventory(directory,entries):
    expected={e["asset"] for e in entries.values()}
    actual={p.name for p in directory.iterdir() if re.fullmatch(r"history-[0-9]{4}\.parquet",p.name)}
    if actual!=expected:raise ValueError("partition inventory differs from manifest; HOLD")


def check_digest(path,entry,destination=None):
    digest,size,token=file_digest(path,destination)
    if digest!=entry["sha256"] or size!=entry["bytes"]:
        raise ValueError("partition byte count or digest mismatch; HOLD")
    return token


def validate_parquet(path,year,entry):
    """Require the exact consumed schema and validate actual timestamp year/rows."""
    import pyarrow as pa
    import pyarrow.compute as pc
    import pyarrow.parquet as pq
    parquet=pq.ParquetFile(path)
    schema=parquet.schema_arrow
    if (len(schema.names)!=len(SNAPSHOT_COLUMNS) or set(schema.names)!=SNAPSHOT_COLUMNS
            or parquet.metadata.num_rows!=entry["rows"]):
        raise ValueError("partition row count or column schema mismatch; HOLD")
    for field in schema:
        t=field.type
        if field.name in TEXT_COLUMNS:
            good=pa.types.is_string(t) or pa.types.is_large_string(t) or (field.name=="winner_id" and pa.types.is_null(t))
        elif field.name in NUMERIC_COLUMNS:
            good=pa.types.is_integer(t) or pa.types.is_floating(t) or pa.types.is_null(t)
        elif field.name=="indoor":
            good=pa.types.is_boolean(t) or pa.types.is_null(t)
        else:
            good=pa.types.is_timestamp(t) and t.tz=="UTC"
        if not good:raise ValueError("partition field type mismatch; HOLD")
    start=end=None; rows=0
    for batch in parquet.iter_batches(columns=["scheduled_at"]):
        times=batch.column(0)
        if times.null_count or not pc.all(pc.equal(pc.year(times),year)).as_py():
            raise ValueError("partition contains another or missing UTC year; HOLD")
        if len(times):
            mm=pc.min_max(times).as_py()
            start=mm["min"] if start is None else min(start,mm["min"])
            end=mm["max"] if end is None else max(end,mm["max"])
        rows+=len(times)
    if rows!=entry["rows"] or (start,end)!=entry["bounds"]:
        raise ValueError("partition timestamp or row witness mismatch; HOLD")


def verify_original(directory,manifest_raw,manifest_token,entries,tokens):
    manifest=directory/"history_manifest.json"
    if file_token(manifest)!=manifest_token or manifest.read_bytes()!=manifest_raw:
        raise ValueError("original manifest changed; HOLD")
    check_inventory(directory,entries)
    for year,entry in entries.items():
        path=directory/entry["asset"]
        if check_digest(path,entry)!=tokens[year]:
            raise ValueError("original partition changed; HOLD")
    if file_token(manifest)!=manifest_token or manifest.read_bytes()!=manifest_raw:
        raise ValueError("original manifest changed; HOLD")


def verified_history(directory,scratch_parent,loader):
    """Read only a complete private scratch copy, checking the source and copy."""
    directory=Path(directory).resolve(); scratch_parent=Path(scratch_parent).resolve()
    if scratch_parent==directory or directory in scratch_parent.parents:
        raise ValueError("scratch overlaps canonical history; HOLD")
    manifest_raw,manifest_token,entries=manifest_entries(directory)
    source_tokens={};copy_tokens={}
    with tempfile.TemporaryDirectory(prefix="bp-verified-",dir=scratch_parent) as tmp:
        scratch=Path(tmp)
        with (scratch/"history_manifest.json").open("xb") as f:f.write(manifest_raw)
        (scratch/"history_manifest.json").chmod(0o400)
        scratch_manifest_token=file_token(scratch/"history_manifest.json")
        for year,entry in sorted(entries.items()):
            path=directory/entry["asset"];target=scratch/entry["asset"]
            source_tokens[year]=check_digest(path,entry,target)
            target.chmod(0o400)
            copy_tokens[year]=check_digest(target,entry)
            validate_parquet(target,year,entry)
        verify_original(directory,manifest_raw,manifest_token,entries,source_tokens)
        raw=loader(scratch)
        # Loader must consume every verified row of every declared year.
        actual=Counter(m.scheduled_at.astimezone(timezone.utc).year for m in raw)
        if actual!={y:e["rows"] for y,e in entries.items()}:
            raise ValueError("loaded history row coverage mismatch; HOLD")
        check_inventory(scratch,entries)
        if file_token(scratch/"history_manifest.json")!=scratch_manifest_token or (scratch/"history_manifest.json").read_bytes()!=manifest_raw:
            raise ValueError("scratch manifest changed during load; HOLD")
        for year,entry in entries.items():
            if check_digest(scratch/entry["asset"],entry)!=copy_tokens[year]:
                raise ValueError("scratch partition changed during load; HOLD")
        verify_original(directory,manifest_raw,manifest_token,entries,source_tokens)
    return raw,manifest_raw,manifest_token,entries,source_tokens


def final_integrity(history,manifest_raw,manifest_token,entries,tokens,contract_path,contract_raw):
    verify_original(history,manifest_raw,manifest_token,entries,tokens)
    if contract_path.read_bytes()!=contract_raw:raise ValueError("frozen contract changed; HOLD")

def save_report(out,result):
    """Exclusive scratch-only report; no earlier partial report is published."""
    # Serialize before opening the destination so invalid diagnostics do not
    # leave a partial report. Existing files are never replaced.
    content=json.dumps(result,indent=2,allow_nan=False)
    with out.open("x",encoding="utf-8") as f:f.write(content)


def main():
    ap=argparse.ArgumentParser()
    ap.add_argument("--source",type=Path,required=True,help="exact authorized detached BackstageTalks/tbt checkout")
    ap.add_argument("--history",type=Path,required=True,help="existing local immutable manifest and partitions")
    ap.add_argument("--contract",type=Path,required=True,help="frozen trusted production feature JSON; no pickle")
    ap.add_argument("--contract-sha256",help="independently pinned SHA256 of exact contract envelope; mandatory for auxiliary inputs")
    ap.add_argument("--auxiliary",type=Path,help="local flat verified frozen auxiliary asset export, required for champion auxiliary features")
    ap.add_argument("--out",type=Path,required=True)
    a=ap.parse_args()
    validate_paths(a.source,a.history,a.contract,a.out,a.auxiliary)
    a.source,a.history,a.contract,a.out=(p.resolve() for p in (a.source,a.history,a.contract,a.out))
    # Inspect the frozen feature contract before touching the local history.
    contract_bytes,envelope,contract=read_contract_document(a.contract,a.contract_sha256)
    if a.auxiliary is not None:a.auxiliary=a.auxiliary.resolve()
    validate_source(a.source)
    a.out.parent.mkdir(parents=True,exist_ok=True)
    sys.dont_write_bytecode=True
    sys.path[:0]=[str(a.source/"api"),str(a.source/"scripts")]
    from tbt.data.history_snapshot import load_partitions
    from tbt.data.history_safety import sanitize_history_identities
    from tbt.services.data_quality import audit_history
    from tbt.services.training import (_enforce_rank_provenance, _augment_atp_leaderboard_features,
                                       _augment_atp_rank_history_features, _augment_wta_rank_history_features,
                                       _augment_wta_season_features)
    from tbt.data.atp_leaderboards import ATP_LEADERBOARD_FEATURE_NAMES, ATPLeaderboardPriors, _surface_key
    from tbt.data.atp_rank_history import ATP_RANK_HISTORY_FEATURE_NAMES
    from tbt.data.wta_rank_history import WTA_RANK_HISTORY_FEATURE_NAMES
    from tbt.data.wta_season_stats import WTA_SEASON_FEATURE_NAMES, WTASeasonPriors
    from tbt.models.feature_builder import FeatureBuilder
    from tbt.models.ensemble import TennisEnsemble
    from tbt.models.symmetry import MODEL_FEATURE_CONTRACT
    validate_contract(contract,known_features=MODEL_FEATURE_CONTRACT)
    groups={"atp_leaderboards":ATP_LEADERBOARD_FEATURE_NAMES,"atp_rank_history":ATP_RANK_HISTORY_FEATURE_NAMES,
            "wta_rank_history":WTA_RANK_HISTORY_FEATURE_NAMES,"wta_season_stats":WTA_SEASON_FEATURE_NAMES}
    active=auxiliary.required_groups(contract["feature_names"],groups)
    specs={}
    if active:
        if a.auxiliary is None:
            raise ValueError("champion auxiliary source bytes are required; HOLD before CDB access")
        specs,active=auxiliary.asset_contract(envelope,contract,groups)
        aux_tokens=auxiliary.verify_auxiliary(a.auxiliary,specs,check_digest)
    raw,manifest_raw,manifest_token,entries,tokens=verified_history(a.history,a.out.parent,load_partitions)
    source_hash=hashlib.sha256(manifest_raw).hexdigest()
    raw,identity=sanitize_history_identities(raw)
    if active:
        import rank_feature_inputs as rank
        # The production pipeline constructs identity/rank priors from
        # sanitized history before train_from_matches applies quality/rank
        # filtering. Keep that identity-only boundary here as well.
        with auxiliary.auxiliary_copy(a.auxiliary,a.out.parent,specs,check_digest) as (root,replay_tokens):
            if aux_tokens!=replay_tokens:raise ValueError("auxiliary inputs changed after preflight; HOLD")
            providers=auxiliary.local_priors(root,raw,rank,ATPLeaderboardPriors,WTASeasonPriors,
                     envelope["frozen_auxiliary_inputs"]["weekly_lists_expected"])
        providers=auxiliary.checked_providers(providers,groups,active,_surface_key)
    accepted,quality=audit_history(raw,now=datetime.fromisoformat(TEST_END).replace(tzinfo=timezone.utc))
    cleaned,ranks=_enforce_rank_provenance(accepted)
    del raw,accepted
    h=historical_rows(cleaned,FeatureBuilder.orient_for_training)
    coverage=(h.assign(month=h.date.str[:7]).groupby(["raw_tour","segment","month"]).agg(
        n=("match_id","size"),totals_present=("totals_present","sum"),oriented_complete=("oriented_complete","sum"),
        prior_complete=("prior_complete","sum")).reset_index())
    result={"source_sha":BASE,"manifest_sha256":source_hash,"contract_sha256":hashlib.sha256(contract_bytes).hexdigest(),
            "policy":{"train":[TRAIN_START,CAL_START],"cal":[CAL_START,TEST_START],"test":[TEST_START,TEST_END],"window":WINDOW,"min_prior_each":MIN_HISTORY},
            "coverage":coverage.to_dict("records"),"provider_calls":0,"production_mutated":False,"status":"HOLD"}
    builder=FeatureBuilder(**{k:contract[k] for k in ("independent_serve_return","independent_direct_rates","point_weighted_quality")})
    frame=builder.build_training_frame(cleaned).merge(h,on="match_id",validate="one_to_one")
    if active:
        augmenters={"atp_leaderboards":_augment_atp_leaderboard_features,
                    "atp_rank_history":_augment_atp_rank_history_features,
                    "wta_rank_history":_augment_wta_rank_history_features,
                    "wta_season_stats":_augment_wta_season_features}
        frame,aux_coverage=auxiliary.augment(frame,cleaned,providers,groups,active,augmenters)
        result["auxiliary_replay"]={"verified":True,"groups":active,"coverage":aux_coverage,
                                    "frozen_manifest_sha256":envelope["frozen_auxiliary_inputs"]["frozen_manifest_sha256"]}
    if len(frame)!=len(h) or not (frame.target==frame.audit_target).all():raise ValueError("baseline orientation mismatch")
    names=contract["feature_names"]
    if not set(names)<=set(MODEL_FEATURE_CONTRACT) or not set(names)<=set(frame.columns):raise ValueError("production features unavailable in baseline frame; HOLD")
    # Use exact production feature names/semantics and the same current ensemble implementation.
    # Research-only mutation of process-local symmetry contract; the new names are all signed differences.
    MODEL_FEATURE_CONTRACT.update(EXTRAS)
    train,cal,test=[x.copy() for x in partitions(eligible(frame))]
    # Both candidates receive identical train/cal/test rows; current-match data NOT input.
    # Primary result is present-current-total subset; missing-current-total subset is sensitivity.
    sizes={g:[int((x.segment.eq(g)&x.totals_present).sum()) for x in (train,cal,test)] for g in ("ATP/WTA","Challenger","ITF")}
    result["paired_sample_sizes"]=sizes
    if active:
        result["auxiliary_replay"]["pit_availability"]={
            name:auxiliary.cohort_availability(part,active) for name,part in
            (("train",train),("calibration",cal),("holdout",test))}
    def finish_report():
        final_integrity(a.history,manifest_raw,manifest_token,entries,tokens,a.contract,contract_bytes)
        if active:auxiliary.verify_auxiliary(a.auxiliary,specs,check_digest,aux_tokens)
        save_report(a.out,result)
    if len(train)<MIN_COUNTS[0] or len(cal)<MIN_COUNTS[1] or len(test)<MIN_COUNTS[2]:
        result["status"]="HOLD_INSUFFICIENT_OVERALL"
        finish_report(); return
    for name,features in (("baseline",names),("candidate",names+EXTRAS)):
        model=TennisEnsemble(list(features),objective=contract["objective"])
        model.excluded_features=set(contract["excluded_features"])
        model.fit(train,cal)
        test[name]=model.predict_proba(test)
    reports={g:report_group(test[test.segment.eq(g)]) for g in sizes}
    result["reports"]=reports
    result["unclassified_report"]=report_group(test[test.segment.eq("UNKNOWN")])
    result["decision"]=gates(reports,sizes)
    result["baseline_break_point_features"]=[k for k in names if "break_point" in k]
    result["baseline_break_point_rate_control"]=[k for k in names if "break_point" in k and k not in contract["excluded_features"]]
    result["status"]="HOLD_OFFLINE_DIAGNOSTIC_ONLY"
    finish_report()

if __name__=="__main__":main()
