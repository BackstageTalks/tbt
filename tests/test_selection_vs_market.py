"""Offline fixtures for the Task 74 aggregate replay."""
from collections import Counter
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import gzip
import json
import sys

import pytest

from research import selection_vs_market as svm
from replay_selection_reliability import prepare, sha


DAY = datetime(2026, 11, 12, 5, 0, tzinfo=timezone.utc)  # 06:00 CET


def fixture(event, *, moment=DAY, p=.65, odds=1.60, other=2.40, depth=.8,
            surface=10, section=None, result=True, side=1, median=1.60,
            group="ATP", version="vfixture"):
    start = moment + timedelta(hours=3)
    quote = moment - timedelta(minutes=2)
    ids = ("private-a-"+event, "private-b-"+event)
    selected = ids[side-1]
    a, b = (odds, other) if side == 1 else (other, odds)
    row = {"event_id": event, "scheduled_at": start.isoformat(), "created_at": quote.isoformat(),
           "model_version": version, "winner_id": selected, "tour": "ATP",
           "competition": group, "round": "R32", "surface": "hard",
           "player1": {"id": ids[0], "probability": p if side == 1 else 1-p},
           "player2": {"id": ids[1], "probability": p if side == 2 else 1-p},
           "raw_model_probability": p, "blinq_probability": .5+(p-.5)*depth,
           "data_depth": depth, "samples": {"player1_surface_matches": surface,
                                             "player2_surface_matches": surface},
           "top_rejection_reasons": [], "selected_section": section, "priced": True,
           "betting": {"selection_id": selected, "odds": odds, "captured_at": quote.isoformat(),
                       "odds_market_median": {f"player{side}": median}, "odds_bookmaker_count": 2,
                       "odds_price_at": quote.isoformat()},
           "two_way_market": {"player1_odds": a, "player2_odds": b,
                              "captured_at": quote.isoformat()}}
    canonical = {"match_id": "canonical-"+event, "player1_id": ids[1], "player2_id": ids[0],
                 "winner_id": selected if result else ids[2-side],
                 "status": "completed" if result is not None else "pending",
                 "scheduled_at": start.isoformat(), "tour": "ATP", "tournament_level": group,
                 "provider_context_json": json.dumps({"provider_event_id": event})}
    return row, canonical


def snapshot(moment, rows):
    return {"schema": 1, "generated_at": moment.isoformat(), "rows": rows,
            "scope": {"post_match_fields_excluded": True}}


def candidate(pair):
    row = pair[0]
    d = Counter()
    return svm.candidate(row, prepare(row, DAY, "2026-11-12", {}, d), DAY, d)


@pytest.mark.parametrize("edge,expected", [(0,"<=0"),(-.02,"<=0"),(.03,"(0,3]"),
    (.0301,"(3,6]"),(.06,"(3,6]"),(.10,"(6,10]"),(.1001,">10"),(None,"unknown")])
def test_edge_bins(edge, expected):
    assert svm.edge_band(edge) == expected


@pytest.mark.parametrize("odds,expected", [(1.19,"<1.2"),(1.2,"[1.2,1.4)"),
    (1.4,"[1.4,1.6)"),(1.6,"[1.6,1.8)"),(1.8,"[1.8,2.2]"),(2.2,"[1.8,2.2]"),(2.21,">2.2")])
def test_odds_bins(odds, expected):
    assert svm.odds_band(odds) == expected


def test_side2_no_vig_and_mismatched_prices():
    pair = fixture("side2", side=2)
    c = candidate(pair)
    assert c.fair == pytest.approx(.6)
    assert c.edge == pytest.approx(.05)
    pair[0]["two_way_market"]["player2_odds"] = 1.8
    c = candidate(pair)
    assert c.fair is None and not svm.select([c], "B")


def test_variants_filters_capacity_and_combined():
    pairs = [fixture("original", section="top_daily", p=.85),
             fixture("agrees", p=.65), fixture("shallow", p=.65, depth=.4),
             fixture("short", p=.72, odds=1.3, other=3.0),
             fixture("value", p=.65, section="value"),
             fixture("no-median", p=.65, median=None),
             fixture("itf", p=.65, group="ITF M15"),
             fixture("under", p=.59), fixture("small-surface", p=.65, surface=7)]
    rows = [candidate(p) for p in pairs]
    ids = lambda v: {r.event for r in svm.select(rows, v)}
    assert ids("A") == {"original"}
    assert ids("B") == {"agrees", "shallow", "short", "value", "no-median", "itf", "small-surface"}
    assert ids("C") == {"agrees", "short", "value", "no-median", "itf"}
    assert [r.event for r in svm.select(rows, "D")] == ["original", "short", "agrees"]
    assert ids("E") == {"original", "agrees"}


def test_e_median_provenance_and_guard_fail_closed():
    rows = []
    for event in ("valid", "future-median", "single-book", "wide", "unknown-guard"):
        row, cdb = fixture(event)
        if event == "future-median":
            row["betting"]["odds_price_at"] = (DAY + timedelta(seconds=1)).isoformat()
        if event == "single-book":
            row["betting"]["odds_bookmaker_count"] = 1
        if event == "wide":
            row["betting"]["odds_market_median"]["player1"] = 1.3
        if event == "unknown-guard":
            row.pop("top_rejection_reasons")
        rows.append(candidate((row,cdb)))
    assert [r.event for r in svm.select(rows,"E")] == ["valid"]


def test_anchor_zero_days_duplicate_and_outcome_independence():
    later = DAY + timedelta(days=1)
    win = fixture("winner", section="top_daily")
    loss = fixture("loser", section="top_daily", result=False)
    pending = fixture("pending", section="top_daily", result=None)
    late = fixture("late", section="top_daily")
    late[0]["betting"]["captured_at"] = (DAY + timedelta(minutes=1)).isoformat()
    no_price = fixture("no-price", moment=later)
    no_price[0]["priced"] = False
    ignored = fixture("ignored", moment=DAY+timedelta(hours=1), section="top_daily")
    snapshots = [snapshot(DAY+timedelta(hours=1), [ignored[0]]),
                 snapshot(later,[no_price[0]]), snapshot(DAY,[win[0],loss[0],pending[0],late[0],win[0]])]
    canonical = [win[1],loss[1],pending[1],late[1],no_price[1],ignored[1]]
    out = svm.evaluate(snapshots,canonical)
    m = out["models"]["vfixture"]
    a = m["variants"]["A"]
    assert (a["selected"],a["n"],a["wins"],a["days_below_2"]) == (3,2,1,1)
    assert a["picks_per_day"] == 1.5 and a["yield"] == pytest.approx(-.2)
    assert a["hit_ci95"] is not None and a["yield_ci95"] is None
    assert out["diagnostics"]["duplicate_model_event"] == 1
    assert out["diagnostics"]["no_valid_prematch_quote"] == 2
    assert m["bands_A_top"]["edge_pp"]["(3,6]"]["n"] == 2
    changed = deepcopy(canonical)
    for row in changed:
        row["status"] = "pending"
    other = svm.evaluate(snapshots,changed)["models"]["vfixture"]["variants"]
    for name,v in m["variants"].items():
        assert (v["selected"],v["picks_per_day"],v["days_below_2"]) == (other[name]["selected"],other[name]["picks_per_day"],other[name]["days_below_2"])
        assert other[name]["n"] == 0 and other[name]["yield"] is None
    assert "private-a-" not in json.dumps(out) and "canonical-winner" not in json.dumps(out)


def test_two_day_yield_ci_and_model_isolation():
    a = fixture("a", section="top_daily")
    b = fixture("b", moment=DAY+timedelta(days=1), section="top_daily", result=False)
    c = fixture("c", section="top_daily", version="vother")
    snaps = [snapshot(DAY,[a[0],c[0]]),snapshot(DAY+timedelta(days=1),[b[0]])]
    out = svm.evaluate(snaps,[a[1],b[1],c[1]])
    assert out == svm.evaluate(snaps,[a[1],b[1],c[1]])
    v = out["models"]["vfixture"]["variants"]["A"]
    assert v["yield_ci95"] == pytest.approx([-1,.6])
    assert out["models"]["vother"]["variants"]["A"]["days"] == 1


@pytest.mark.parametrize("real_parquet", [False, True])
def test_cli_one_json_and_tamper_fails_closed(tmp_path,monkeypatch,capsys,real_parquet):
    # Real gzip, inventory, manifest and CLI in both cases. The true parquet
    # roundtrip runs in replay CI, whose existing dependencies include pyarrow.
    import pandas as pd
    row,cdb = fixture("cli-private",section="top_daily")
    pred,history = tmp_path/"pred",tmp_path/"history"
    pred.mkdir();history.mkdir()
    source = pred/"selection_candidates_2026-11.json.gz"
    with gzip.open(source,"wt") as f:
        json.dump({"schema":1,"month":"2026-11","snapshots":[snapshot(DAY,[row])]},f)
    canonical = history/"history-2026.parquet"
    if real_parquet:
        pytest.importorskip("pyarrow")
        pd.DataFrame([cdb]).to_parquet(canonical,index=False)
    else:
        canonical.write_bytes(b"local fixture parquet placeholder")
    hm = history/"history_manifest.json"
    def inventory(folder, paths, prefix):
        manifest = folder/"_tbt_bundle_manifest.json"
        manifest.write_text(json.dumps({"files":{p.name:{"sha256":sha(p)} for p in paths}}))
        assets = {"assets":[{"name":p.name,"id":i,"size":p.stat().st_size,"updated_at":"fixed"}
                             for i,p in enumerate([*paths,manifest])]}
        path = tmp_path/(prefix+".json")
        path.write_text(json.dumps(assets))
        return str(path)
    sources, histories = [source], [canonical]
    if real_parquet:
        moment = DAY.replace(year=2027, month=1, day=2)
        row2, cdb2 = fixture("cli-private2", moment=moment, section="top_daily")
        sources.append(pred / "selection_candidates_2027-01.json.gz")
        with gzip.open(sources[-1], "wt") as f:
            json.dump({"schema":1,"month":"2027-01","snapshots":[snapshot(moment,[row2])]}, f)
        histories.append(history / "history-2027.parquet")
        pd.DataFrame([cdb2]).to_parquet(histories[-1], index=False)
    years = {p.stem[-4:]: {"sha256": sha(p)} for p in histories}
    hm.write_text(json.dumps({"years": years}))
    pred_pin = inventory(pred, sources, "pred-pin")
    history_pin = inventory(history,[*histories,hm],"history-pin")
    if not real_parquet:
        monkeypatch.setattr(pd,"read_parquet",lambda path,columns: pd.DataFrame([cdb])[columns])
    monkeypatch.setattr(sys,"argv",["selection_vs_market.py","--snapshots",*map(str, sources),"--canonical",*map(str, histories),
        "--prediction-before",pred_pin,"--prediction-after",pred_pin,"--history-before",history_pin,"--history-after",history_pin])
    svm.main()
    stdout = capsys.readouterr().out
    assert len(stdout.splitlines()) == 1 and "cli-private" not in stdout
    assert json.loads(stdout)["models"]["vfixture"]["variants"]["A"]["wins"] == len(histories)
    if not real_parquet:
        # The 2026-only run above succeeds when neither manifest advertises 2027.
        missing = history / "history-2027.parquet"
        for manifest in ("history", "bundle"):
            advertised = {**years, "2027": {"sha256": "0"*64}}
            hm.write_text(json.dumps({"years": advertised if manifest == "history" else years}))
            paths = [canonical, hm]
            if manifest == "bundle":
                missing.write_bytes(b"advertised only")
                paths.append(missing)
            inventory(history, paths, "history-pin")
            missing.unlink(missing_ok=True)
            with pytest.raises(ValueError, match="2027 history advertised"):
                svm.main()
    for year in years:
        bad = {**years, year: {"sha256": "0"*64}}
        hm.write_text(json.dumps({"years": bad}))
        inventory(history, [*histories, hm], "history-pin")
        with pytest.raises(ValueError, match=year + ".*SHA256"):
            svm.main()
    canonical.write_bytes(b"tampered")
    with pytest.raises(ValueError,match="missing or partial|checksum mismatch"):
        svm.main()
    assert capsys.readouterr().out == ""


def test_missing_cdb_does_not_replace_top_ranked_and_itf_not_atp():
    unknown = fixture("unmatched", p=.92, group="ITF M15")
    matched = [fixture(str(i), p=p) for i,p in enumerate((.82,.72,.65))]
    report = svm.evaluate([snapshot(DAY,[unknown[0],*[x[0] for x in matched]])],
                          [x[1] for x in matched])
    m = report["models"]["vfixture"]
    assert m["variants"]["D"]["selected"] == 3
    assert m["variants"]["D"]["n"] == 2
    assert m["bands_all_priced"]["competition"]["ITF"]["selected"] == 1
    assert m["bands_all_priced"]["competition"]["ATP"]["selected"] == 3
    assert report["settlement_diagnostics"]["no_canonical_event"] == 1
