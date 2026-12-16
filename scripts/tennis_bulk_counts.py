"""Aggregate counts only, no CDB, no retries."""
import json
import os
import sys
from dataclasses import replace
from apish_cdb_pilot import fetch, derive

def metrics(rows, ash):
    ids = [r.get("match_id" if ash else "id") for r in rows]
    valid = [i for i in ids if i]
    report = dict(rows=len(rows), unique=len(set(valid)), missing_ids=len(ids)-len(valid),
                  duplicates=len(valid)-len(set(valid)))
    if ash:
        report["valid_stats"] = sum(bool(derive(r.get("stats"), r.get("opponent_stats"))) for r in rows)
        report["ace_df"] = sum(all(type((r.get(s) or {}).get(k)) is int and r[s][k]>=0
            for s in ("stats","opponent_stats") for k in ("aces","double_faults")) for r in rows)
    else:
        report["has_stats"] = sum(r.get("has_stats") is True for r in rows)
        report["embedded"] = sum(bool(r.get("stats")) for r in rows)
    return report

def main():
    if sys.argv[1:] == ["--test"]:
        assert metrics([{"id":1},{"id":1}],False)["duplicates"] == 1
        assert metrics([{"match_id":"1"}],True)["ace_df"] == 0
        print("OFFLINE_OK")
        return
    from tbt.config import settings
    from tbt.providers.rapidapi import RapidTennisClient
    host = "tennisraptor-data-api.p.rapidapi.com"
    client = RapidTennisClient(replace(settings, rapidapi_host=host, rapidapi_base_url="https://"+host))
    client.request_limit = 2
    client.retry_attempts = 1
    assert client.request_budget and os.environ.get("APISH_KEY") and os.environ.get("BLINQ_SHARED_API_BUDGET_TOKEN")
    completed = 0
    try:
        for ash in (True,False):
            for tour, player in (("atp","Novak Djokovic"),("wta","Aryna Sabalenka")):
                label = ("ASH" if ash else "Raptor") + "-" + tour
                try:
                    if ash:
                        data, status = fetch(os.environ["APISH_KEY"],player,tour)
                        if status != "ok":
                            print("BULK_STOP",label,status)
                            break
                        rows = data["matches"]
                        page = data.get("next_offset") is not None
                    else:
                        data = client._get("/matches",params={"circuit":tour,"level":"challenger",
                            "from":"2026-06-01","to":"2026-12-15","limit":100})
                        rows = data["data"]
                        page = bool((data.get("meta") or {}).get("next_cursor"))
                    print("BULK_RESULT",label,json.dumps(dict(metrics(rows,ash),more=page,
                          requested=500 if ash else 100, credits=data.get("credits_used") if ash else None)),flush=True)
                    completed += 1
                except Exception as exc:
                    print("BULK_STOP",label,type(exc).__name__)
                    break
        print("BULK_END",completed,client.request_count,client.rate_limit_remaining)
        if completed != 4:
            raise SystemExit(1)
    finally:
        client.close()

if __name__ == "__main__":
    main()
