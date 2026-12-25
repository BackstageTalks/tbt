"""Checked, local-only auxiliary feature replay for the read-only PBP holdout.

The file layout maps an authorized, flat frozen-release export into disposable
scratch. No release/provider download, runner identity spoofing, or protected
training certificate bypass is used. Production as-of providers/augmentation
are injected from the exact clean source checkout.
"""
from __future__ import annotations

from contextlib import contextmanager
import json
from datetime import date
from pathlib import Path
import re
import tempfile

import numpy as np

# Generic asset names/layout of the existing frozen training contract, not bytes,
# private digests or any player/CDB records.
AUX_LAYOUT = {
    "frozen__atp-leaderboards__atp_leaderboards_1991_2026_52week_career.csv":
        "atp-leaderboards/atp_leaderboards_1991_2026_52week_career.csv",
    "frozen__atp-leaderboards___tbt_bundle_manifest.json":
        "atp-leaderboards/_tbt_bundle_manifest.json",
    "frozen__wta-season-stats__wta_stats_2010_2026_serving_returning.csv":
        "wta-season-stats/wta_stats_2010_2026_serving_returning.csv",
    "frozen__wta-season-stats___tbt_bundle_manifest.json":
        "wta-season-stats/_tbt_bundle_manifest.json",
    "frozen__rank-feature-inputs__profiles__player_profiles.json":
        "rank-feature-inputs/profiles/player_profiles.json",
    "frozen__rank-feature-inputs__profiles___tbt_bundle_manifest.json":
        "rank-feature-inputs/profiles/_tbt_bundle_manifest.json",
    "frozen__rank-feature-inputs__source__sackmann-atp-rankings.tar.gz":
        "rank-feature-inputs/source/sackmann-atp-rankings.tar.gz",
    "frozen__rank-feature-inputs__source__sackmann-wta-rankings.tar.gz":
        "rank-feature-inputs/source/sackmann-wta-rankings.tar.gz",
    "frozen__rank-feature-inputs__source__weekly-rank-lists.json.gz":
        "rank-feature-inputs/source/weekly-rank-lists.json.gz",
    "frozen__rank-feature-inputs__source__wta_official_singles_2026_post_sackmann.csv.gz":
        "rank-feature-inputs/source/wta_official_singles_2026_post_sackmann.csv.gz",
    "frozen__training-source-metadata__rank_source_acquisition.json":
        "training-source-metadata/rank_source_acquisition.json",
    "frozen__training-source-metadata__wta_supplement_audit.json":
        "training-source-metadata/wta_supplement_audit.json",
}
KNOWN = {
    "atp_leaderboards": ("atp", "atp_leaderboard_known_both"),
    "atp_rank_history": ("atp", "atp_hist_known_both"),
    "wta_rank_history": ("wta", "wta_hist_known_both"),
    "wta_season_stats": ("wta", "wta_season_stats_known_both"),
}


def required_groups(names, groups):
    active=[]
    for group, columns in groups.items():
        overlap=set(columns)&set(names)
        if overlap and overlap!=set(columns):
            raise ValueError("partial auxiliary feature family in frozen contract; HOLD")
        if overlap:active.append(group)
    return active


def asset_contract(envelope, contract, groups):
    """Trust only a supplied frozen provenance envelope, never inferred hashes."""
    active=required_groups(contract["feature_names"],groups)
    if not active:return {},active
    if not isinstance(envelope,dict) or envelope.get("contract_fields")!=contract:
        raise ValueError("verified frozen auxiliary provenance envelope required; HOLD")
    meta=envelope.get("frozen_auxiliary_inputs")
    if (not isinstance(meta,dict) or not isinstance(meta.get("assets"),list)
            or not isinstance(meta.get("auxiliary_features"),dict)
            or any(meta["auxiliary_features"].get(k)!=list(v) for k,v in groups.items())
            or not isinstance(meta.get("release"),str)
            or not meta["release"].startswith("blinq-full-training-backup-")
            or any(not isinstance(meta.get(k),str) or not re.fullmatch(r"[a-f0-9]{64}",meta[k])
                   for k in ("frozen_manifest_sha256","certificate_sha256"))):
        raise ValueError("incomplete frozen auxiliary contract; HOLD")
    weekly=meta.get("weekly_lists_expected")
    if not isinstance(weekly,dict) or set(weekly)!={"atp","wta"}:
        raise ValueError("missing frozen weekly rank coverage proof; HOLD")
    for row in weekly.values():
        if (not isinstance(row,dict) or set(row)!={"status","archive_end","latest_date","lists_added"}
                or row["status"]!="extended" or type(row["lists_added"]) is not int or row["lists_added"]<=0
                or any(not isinstance(row[k],str) for k in ("archive_end","latest_date"))
                or date.fromisoformat(row["latest_date"])<=date.fromisoformat(row["archive_end"])):
            raise ValueError("invalid frozen weekly rank coverage proof; HOLD")
    specs={}
    for entry in meta["assets"]:
        if (not isinstance(entry,dict) or entry.get("asset") not in AUX_LAYOUT
                or entry["asset"] in specs or type(entry.get("bytes")) is not int or entry["bytes"]<=0
                or not isinstance(entry.get("sha256"),str)
                or not re.fullmatch(r"[a-f0-9]{64}",entry["sha256"])):
            raise ValueError("invalid auxiliary asset evidence; HOLD")
        specs[entry["asset"]]=entry
    if (set(specs)!=set(AUX_LAYOUT) or type(meta.get("asset_count")) is not int
            or meta["asset_count"]!=len(specs)
            or type(meta.get("total_compressed_bytes")) is not int
            or meta["total_compressed_bytes"]!=sum(e["bytes"] for e in specs.values())):
        raise ValueError("incomplete auxiliary asset inventory; HOLD")
    return specs,active


def verify_auxiliary(directory,specs,check_digest,tokens=None):
    if not directory.is_dir():raise ValueError("local frozen auxiliary directory unavailable; HOLD")
    seen={}
    for name in sorted(specs):
        seen[name]=check_digest(directory/name,specs[name])
        if tokens is not None and seen[name]!=tokens[name]:
            raise ValueError("frozen auxiliary input changed; HOLD")
    return seen


@contextmanager
def auxiliary_copy(directory,scratch_parent,specs,check_digest):
    """Read and verify each immutable input, then use an isolated scratch copy."""
    directory=Path(directory).resolve();scratch_parent=Path(scratch_parent).resolve()
    if scratch_parent==directory or directory in scratch_parent.parents:
        raise ValueError("auxiliary scratch overlaps frozen input directory; HOLD")
    with tempfile.TemporaryDirectory(prefix="bp-auxiliary-",dir=scratch_parent) as tmp:
        root=Path(tmp);source_tokens={};copy_tokens={}
        for name,entry in sorted(specs.items()):
            dst=root/AUX_LAYOUT[name];dst.parent.mkdir(parents=True,exist_ok=True)
            source_tokens[name]=check_digest(directory/name,entry,dst)
            dst.chmod(0o400)
            copy_tokens[name]=check_digest(dst,entry)
        verify_auxiliary(directory,specs,check_digest,source_tokens)
        yield root,source_tokens
        for name,entry in specs.items():
            if check_digest(root/AUX_LAYOUT[name],entry)!=copy_tokens[name]:
                raise ValueError("auxiliary scratch input changed during replay; HOLD")
        verify_auxiliary(directory,specs,check_digest,source_tokens)


def local_priors(root,matches,rank,atp_leaderboard_class,wta_season_class,expected_weekly):
    """Use production's pure parsing/identity/PIT methods on already verified bytes.

    Intentionally do not invoke load_rank_feature_inputs: its frozen branch
    requires an actual protected training run certificate; its other branch
    may access releases. No artificial GitHub environment or bypass.
    """
    base=root/"rank-feature-inputs";source=base/"source";profiles=base/"profiles"
    atp_dir=base/"atp";wta_dir=base/"wta"
    metadata=root/"training-source-metadata"
    manifest=json.loads((metadata/"rank_source_acquisition.json").read_text())
    for name in (rank.ATP_ASSET,rank.WTA_ASSET):
        expected=rank._manifest_asset(manifest,name)
        if rank._sha256(source/name)!=expected["sha256"]:
            raise ValueError("rank source audit checksum mismatch; HOLD")
    rank._safe_extract(source/rank.ATP_ASSET,atp_dir)
    rank._safe_extract(source/rank.WTA_ASSET,wta_dir)
    audit=json.loads((metadata/"wta_supplement_audit.json").read_text())
    supplement=source/Path(rank.WTA_OFFICIAL_SUPPLEMENT_PATH).name
    if rank._sha256(supplement)!=(audit.get("singles") or {}).get("gzip_sha256"):
        raise ValueError("WTA supplement audit checksum mismatch; HOLD")
    atp_players=rank._exact_file(atp_dir,"atp_players.csv")
    wta_players=rank._exact_file(wta_dir,"wta_players.csv")
    atp_files=rank._ranking_files(atp_dir,"atp")
    wta_files=rank._ranking_files(wta_dir,"wta")
    by_tour,by_id=rank.load_profiles(profiles/"player_profiles.json")
    canonical=rank.build_canonical_players(list(matches),tour="wta",profile_by_tour_id=by_tour,profile_by_id=by_id)
    rows,report=rank.build_crosswalk(canonical,rank.load_sackmann_players(wta_players))
    if len(canonical)>=1000 and int(report.get("resolved") or 0)<1000:
        raise ValueError("WTA rank identity crosswalk unexpectedly incomplete; HOLD")
    atp=rank.ATPRankHistory.from_sackmann(atp_players,atp_files)
    wta=rank.WTARankHistory.from_sackmann(wta_players,wta_files,
                  canonical_to_sackmann=rank.crosswalk_mapping(rows),supplement_csvs=(supplement,))
    # frozen=True in this pure helper prohibits network fallback and raises
    # instead of silently omitting a broken weekly list.
    weekly=rank._extend_with_weekly_lists("offline-local",source/rank.WEEKLY_LISTS_FILE,True,atp,wta)
    if weekly.get("status")!="read" or weekly.get("sha256")!=rank._sha256(source/rank.WEEKLY_LISTS_FILE):
        raise ValueError("frozen weekly ranking input was not loaded; HOLD")
    for tour,expected in expected_weekly.items():
        actual=weekly.get(tour) or {}
        if any(actual.get(k)!=v for k,v in expected.items()):
            raise ValueError("weekly rank extension differs from frozen provenance; HOLD")
    return {
        "atp_leaderboards":atp_leaderboard_class.from_csv(root/AUX_LAYOUT["frozen__atp-leaderboards__atp_leaderboards_1991_2026_52week_career.csv"]),
        "atp_rank_history":atp,
        "wta_rank_history":wta,
        "wta_season_stats":wta_season_class.from_csv(root/AUX_LAYOUT["frozen__wta-season-stats__wta_stats_2010_2026_serving_returning.csv"]),
    }



class PITProvider:
    """Verify each historical lookup independently while retaining production output."""

    def __init__(self,name,provider,columns,atp_surface_key):
        self.name=name;self.provider=provider;self.columns=list(columns);self.atp_surface_key=atp_surface_key

    def features_for_match(self,match,*,current=False):
        if current is not False:raise ValueError("current season snapshot forbidden in historical replay; HOLD")
        tour,known_key=KNOWN[self.name]
        wanted=str(match.tour or "").lower()==tour
        season_family=self.name in ("atp_leaderboards","wta_season_stats")
        out=(self.provider.features_for_match(match,current=False) if season_family
             else self.provider.features_for_match(match))
        if set(out)!=set(self.columns) or not np.isfinite(np.asarray(list(out.values()),dtype=float)).all():
            raise ValueError("incomplete or nonfinite point-in-time input; HOLD")
        if not wanted:
            if any(float(v)!=0 for v in out.values()):raise ValueError("cross-tour auxiliary leakage; HOLD")
            return out
        if not season_family:
            cutoff=match.scheduled_at.date()
            kwargs1={"player_id":match.player1_id} if tour=="wta" else {}
            kwargs2={"player_id":match.player2_id} if tour=="wta" else {}
            p1=self.provider._snapshot(match.player1_name,cutoff,**kwargs1)
            p2=self.provider._snapshot(match.player2_name,cutoff,**kwargs2)
            for snapshot in (p1,p2):
                if snapshot is not None and not snapshot["date"]<cutoff:
                    raise ValueError("same-day/future rank snapshot in replay; HOLD")
            if float(out[known_key])!=float(p1 is not None and p2 is not None):
                raise ValueError("rank availability differs from prior snapshot; HOLD")
            return out
        expected={k:0. for k in self.columns}
        season=int(match.scheduled_at.year)-1
        if self.name=="atp_leaderboards":
            period=self.provider._period_for_match(match,current=False)
            if period!=str(season):raise ValueError("non-prior ATP season in history; HOLD")
            surface=self.atp_surface_key(match.surface)
            p1=self.provider.player_snapshot(match.player1_name,period=period,surface=surface)
            p2=self.provider.player_snapshot(match.player2_name,period=period,surface=surface)
            for feature in self.columns:
                if feature in ("atp_leaderboard_known_both","atp_surface_leaderboard_known_both"):
                    suffix="surface" if feature=="atp_surface_leaderboard_known_both" else "all"
                    expected[feature]=float(all(p1.get(m+"_"+suffix) is not None and p2.get(m+"_"+suffix) is not None
                                                for m in ("serve_rating","return_rating","pressure_rating")))
                else:
                    metric=feature.removeprefix("atp_").removesuffix("_diff")
                    key=(metric.removeprefix("surface_")+"_surface" if metric.startswith("surface_") else metric+"_all")
                    if p1.get(key) is not None and p2.get(key) is not None:expected[feature]=float(p1[key])-float(p2[key])
        else:
            p1=self.provider.player_snapshot(match.player1_name,season=season)
            p2=self.provider.player_snapshot(match.player2_name,season=season)
            known=True
            for feature in self.columns:
                if feature==known_key:continue
                metric=feature.removeprefix("wta_").removesuffix("_diff")
                if p1.get(metric) is None or p2.get(metric) is None:known=False
                else:expected[feature]=float(p1[metric])-float(p2[metric])
            expected[known_key]=float(known)
        if any(not np.isclose(float(out[k]),value,rtol=0,atol=1e-10) for k,value in expected.items()):
            raise ValueError("season features differ from previous completed season; HOLD")
        return out


def checked_providers(providers,groups,active,atp_surface_key):
    return {name:PITProvider(name,providers[name],groups[name],atp_surface_key) for name in active}

def augment(frame,matches,providers,groups,active,production_augmenters):
    """Exactly the production historical augmenters, not current snapshot values."""
    coverage={}
    for name in active:
        provider=providers.get(name)
        if provider is None:raise ValueError("auxiliary provider unavailable; HOLD")
        frame,coverage[name]=production_augmenters[name](frame,matches,provider,inplace=True)
        if not set(groups[name])<=set(frame.columns) or not np.isfinite(frame[list(groups[name])].to_numpy(dtype=float)).all():
            raise ValueError("invalid augmented feature values; HOLD")
    return frame,coverage


def cohort_availability(frame,active):
    """Distinguish genuine PIT-missing values from an entirely unpopulated family."""
    report={}
    for group in active:
        tour,key=KNOWN[group];rows=frame[frame.tour.str.lower()==tour];flags=rows[key].to_numpy()
        if not np.isin(flags,[0,1]).all():raise ValueError("invalid PIT availability flag; HOLD")
        report[group]={"rows":len(rows),"known_both":int(flags.sum())}
        if len(rows) and not flags.any():
            raise ValueError("auxiliary family has no point-in-time observations in cohort; HOLD")
    return report
