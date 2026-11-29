"""ITF historical gap-fill STAGING (read-only for CDB).

For ITF matches imported from historical sources (match_id 'hist-js:*', no
native RapidAPI ID, no serve/return stats) this job:
  1. scans the RapidAPI daily calendar for the tournament week (7 days, ITF
     categories only) and links a CDB match to a RapidAPI event ONLY when both
     players' normalized surnames match exactly one event that week,
  2. fetches statistics for linked events and parses them with the production
     parser (``parse_statistics``).
Output: JSONL staging rows + report. NO CDB writes. Import into CDB happens
later through the existing guarded canonical writer after owner review.
"""
from __future__ import annotations

import argparse
import glob
import gzip
import json
import re
import unicodedata
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from pathlib import Path


def norm_last(name: str) -> str:
    s = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode().lower()
    parts = re.sub(r"[^a-z ]", " ", s).split()
    return parts[-1] if parts else ""


def load_targets(history_dir: str, start: date, end: date) -> dict[date, list[dict]]:
    import pandas as pd
    weeks: dict[date, list[dict]] = defaultdict(list)
    for year in range(start.year, end.year + 1):
        for f in glob.glob(f"{history_dir}/history-{year}.parquet"):
            d = pd.read_parquet(f, columns=["match_id", "scheduled_at", "player1_name",
                                            "player2_name", "player1_id", "player2_id",
                                            "winner_id", "tournament", "tournament_level", "stats_json"])
            # Never pay for a match the CDB already holds under a native
            # provider row (2022+ hist-js ITF is ~95 % duplicated there).
            iso = lambda t: date.fromisoformat(str(t)[:10]).isocalendar()[:2]
            native = d[~d.match_id.astype(str).str.startswith("hist-js")]
            native_keys = {(iso(t), tuple(sorted((norm_last(a), norm_last(b)))))
                           for t, a, b in zip(native.scheduled_at, native.player1_name, native.player2_name)}
            d = d[d.match_id.astype(str).str.startswith("hist-js")
                  & d.tournament_level.astype(str).str.lower().str.contains("itf")
                  & ~d.stats_json.fillna("").str.contains("p1_service_points_won")]
            for row in d.itertuples(index=False):
                mid, t, a, b = row.match_id, row.scheduled_at, row.player1_name, row.player2_name
                day = date.fromisoformat(str(t)[:10])
                if (iso(t), tuple(sorted((norm_last(a), norm_last(b))))) in native_keys:
                    continue
                if start <= day <= end:
                    identity = {"match_id": str(mid), "week": day.isoformat(),
                                "player1_id": str(row.player1_id), "player2_id": str(row.player2_id),
                                "player1_name": str(a), "player2_name": str(b),
                                "winner_id": str(row.winner_id or ""), "tournament": str(row.tournament or ""),
                                "tournament_level": str(row.tournament_level or "")}
                    weeks[day].append({"match_id": mid, "p1": a, "p2": b, "identity": identity})
    return dict(sorted(weeks.items()))


def run(client, weeks: dict, out: Path, max_requests: int) -> dict:
    from tbt.providers.budget import RequestBudgetExceeded
    from tbt.providers.statistics import parse_statistics
    client.request_limit = max_requests
    out.mkdir(parents=True, exist_ok=True)
    rep = {"schema": 1, "cdb_writes": 0, "weeks": 0, "targets": 0, "linked": 0,
           "ambiguous": 0, "stats_rows": 0, "stats_with_serve_return": 0}
    fp = gzip.open(out / "staging.jsonl.gz", "wt", encoding="utf-8")
    try:
        for start, targets in weeks.items():
            if client.request_count + 80 > max_requests:
                rep["stopped"] = "budget"
                break
            rep["weeks"] += 1
            rep["targets"] += len(targets)
            completed_rows: list[str] = []
            completed_stats = completed_serve_return = 0
            index: dict[frozenset, list] = defaultdict(list)
            for k in range(7):
                day = start + timedelta(days=k)
                for cat in client.calendar_categories(day):
                    if "itf" not in json.dumps(cat).lower():
                        continue
                    cid = client._category_id(cat)
                    if cid is None:
                        continue
                    for raw in client.category_events(cid, day) or []:
                        h, a = raw.get("homeTeam") or {}, raw.get("awayTeam") or {}
                        key = frozenset((norm_last(h.get("name")), norm_last(a.get("name"))))
                        index[key].append((raw, norm_last(h.get("name"))))
            for t in targets:
                key = frozenset((norm_last(t["p1"]), norm_last(t["p2"])))
                hits = {r[0].get("id"): r for r in index.get(key, []) if r[0].get("id")}
                if len(hits) != 1 or len(key) != 2:
                    rep["ambiguous"] += int(len(hits) > 1)
                    continue
                if client.request_count + 1 > max_requests:
                    rep["stopped"] = "budget"
                    break
                eid, (raw, home_last) = next(iter(hits.items()))
                rep["linked"] += 1
                try:
                    payload = client.event_statistics(eid)
                    stats = parse_statistics(payload, home_is_player1=(home_last == norm_last(t["p1"])))
                except RequestBudgetExceeded:
                    raise
                except Exception as exc:
                    stats, payload = {}, {"error": type(exc).__name__}
                completed_stats += int(bool(stats))
                completed_serve_return += int("p1_service_points_won" in stats)
                # CDB-ready row: canonical parsed stats + the raw provider
                # payload + the same identity/marker keys the CDB writer
                # uses, so import is a pure merge (no second API call ever).
                completed_rows.append(json.dumps({"match_id": t["match_id"], "provider_event_id": eid,
                                     "week": start.isoformat(), "stats": stats,
                                     "home_is_player1": home_last == norm_last(t["p1"]),
                                     "raw_statistics": payload,
                                     "canonical_identity": t.get("identity"),
                                     "source_event": raw,
                                     "provider_context": {
                                         "_tbt_provider_event_id": str(eid),
                                         "_tbt_statistics": {
                                             "schema": 3, "event_id": str(eid), "source": "tennisapi1",
                                             "fetched_at": datetime.now(timezone.utc).isoformat(),
                                             "status": "ok" if stats else "unavailable",
                                             "origin": "itf_week_gapfill_stage"}}}) + "\n")
            else:
                fp.writelines(completed_rows)
                rep["stats_rows"] += completed_stats
                rep["stats_with_serve_return"] += completed_serve_return
                rep["last_complete_week"] = start.isoformat()
                continue
            break
    except RequestBudgetExceeded as exc:
        rep["stopped"] = "budget"
        rep["budget_stop_reason"] = str(exc)
    finally:
        fp.close()
    rep["requests"] = client.request_count
    (out / "report.json").write_text(json.dumps(rep, indent=2), encoding="utf-8")
    return rep


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--history-dir", required=True)
    ap.add_argument("--start", required=True)
    ap.add_argument("--end", required=True)
    ap.add_argument("--max-requests", type=int, default=200)
    ap.add_argument("--out", default=".cache/itf-gapfill")
    a = ap.parse_args()
    if not 1 <= a.max_requests <= 10000:
        raise SystemExit("max-requests must be 1..10000")
    from tbt.providers.rapidapi import RapidTennisClient
    weeks = load_targets(a.history_dir, date.fromisoformat(a.start), date.fromisoformat(a.end))
    rep = run(RapidTennisClient(), weeks, Path(a.out), a.max_requests)
    print("ITF_GAPFILL_STAGE " + json.dumps(rep))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
