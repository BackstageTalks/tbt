"""Read-only paired transport test; aggregate output only."""
import argparse
import json
import os
from collections import Counter
from dataclasses import replace
from urllib.request import build_opener, Request, HTTPRedirectHandler
from urllib.parse import urlencode

HOST = "tennis-abstract-api-by-api-sh.p.rapidapi.com"
PATH = "/tennisabstract/v1/matches"
DIRECT = "https://api.api.sh" + PATH
SAMPLES = (("Novak Djokovic", "atp"), ("Aryna Sabalenka", "wta"))

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None

def parameters(player, tour):
    p = {"player": player, "tour": tour, "limit": 500, "raw": 0}
    if tour == "wta":
        p["career"] = "true"
    return p

def index(payload):
    if not isinstance(payload, dict) or payload.get("success") is False:
        raise ValueError("invalid payload")
    rows = payload.get("matches")
    if not isinstance(rows, list) or not 1 <= len(rows) <= 500:
        raise ValueError("invalid rows")
    out = {}
    for row in rows:
        identity = row.get("match_id") if isinstance(row, dict) else None
        if not isinstance(identity, (str, int)) or not identity or identity in out:
            raise ValueError("invalid/duplicate identity")
        out[identity] = row
    return out

def compare(a, b):
    x, y = index(a), index(b)
    common = set(x) & set(y)
    fields = Counter()
    stat_fields = Counter()
    same_row = same_stats = stat_rows_both = 0
    for i in common:
        r, s = x[i], y[i]
        same_row += r == s
        for k in set(r) | set(s):
            if k not in r or k not in s or r[k] != s[k]:
                fields[k] += 1
        eq = True
        both = True
        for side in ("stats", "opponent_stats"):
            q, t = r.get(side), s.get(side)
            if side not in r or side not in s or q != t:
                eq = False
            if not isinstance(q, dict) or not isinstance(t, dict):
                both = False
                continue
            for k in set(q) | set(t):
                if k not in q or k not in t or q[k] != t[k]:
                    stat_fields[side + "." + k] += 1
        same_stats += eq
        stat_rows_both += both
    meta = ("player", "applied_filters", "next_offset", "total", "offset", "limit")
    return {"direct_rows":len(x), "rapidapi_rows":len(y), "common_ids":len(common),
            "direct_only":len(set(x)-set(y)), "rapidapi_only":len(set(y)-set(x)),
            "identical_rows":same_row, "identical_bilateral_stat_rows":same_stats,
            "both_have_stat_objects":stat_rows_both,
            "order_equal":list(x)==list(y), "different_row_fields":dict(fields),
            "different_stat_fields":dict(stat_fields),
            "metadata_equal":{k:(k in a)==(k in b) and a.get(k)==b.get(k) for k in meta},
            "next_offset_direct":a.get("next_offset"), "next_offset_rapidapi":b.get("next_offset"),
            "data_equal":len(x)==len(y)==len(common)==same_row and list(x)==list(y)
                         and all((k in a)==(k in b) and a.get(k)==b.get(k) for k in meta)}

def selftest():
    a={"matches":[{"match_id":"1","stats":{"aces":5},"opponent_stats":{"aces":0}}],"next_offset":None}
    assert compare(a,a)["data_equal"]
    b={"matches":[{"match_id":"1","stats":{"aces":6},"opponent_stats":{"aces":0}}],"next_offset":None}
    r=compare(a,b)
    assert not r["data_equal"] and r["different_stat_fields"]=={"stats.aces":1}
    assert compare(a,{"matches":[{"match_id":"2"}]})["common_ids"]==0
    try:
        index({"matches":[a["matches"][0]]*2})
    except ValueError:
        pass
    else:
        raise AssertionError("duplicates not rejected")
    print("PARITY_SELFTEST_PASSED")

def direct(key, params):
    req=Request(DIRECT+"?"+urlencode(params),headers={"x-api-key":key,"Accept":"application/json"})
    with build_opener(NoRedirect()).open(req,timeout=60) as res:
        data=res.read(8_000_001)
    if len(data)>8_000_000:
        raise ValueError("oversized response")
    return json.loads(data)

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--selftest",action="store_true")
    args=parser.parse_args()
    if args.selftest:
        selftest()
        return
    from tbt.config import settings
    from tbt.providers.rapidapi import RapidTennisClient
    ash=os.environ.get("APISH_KEY")
    if not ash or not os.environ.get("RAPIDAPI_KEY"):
        raise SystemExit("missing approved key")
    cfg=replace(settings,rapidapi_host=HOST,rapidapi_base_url="https://"+HOST)
    client=RapidTennisClient(cfg)
    client.request_limit=2
    client.retry_attempts=1
    if client.request_budget is None:
        raise SystemExit("shared reservation required")
    remaining=None
    def receipt(response):
        nonlocal remaining
        val=response.headers.get("x-ratelimit-credits-remaining")
        remaining=int(val) if val and val.isascii() and val.isdigit() else None
    client.client.event_hooks["response"].append(receipt)
    report=[]
    direct_attempts=0
    try:
        for name,tour in SAMPLES:
            if report and (remaining is None or remaining<=1):
                raise ValueError("credit guard")
            p=parameters(name,tour)
            rapid=client._get(PATH,params=p)
            index(rapid)
            direct_attempts+=1
            ash_data=direct(ash,p)
            r=compare(ash_data,rapid)
            r.update(tour=tour,rapidapi_credits_remaining=remaining)
            report.append(r)
            print("PARITY_SAMPLE",json.dumps(r,sort_keys=True),flush=True)
        print("PARITY_FINAL",json.dumps({"samples":len(report),"all_data_equal":all(r["data_equal"] for r in report),
              "rapidapi_requests":client.request_count,"direct_requests":direct_attempts,"cdb_writes":0},sort_keys=True))
    except Exception as exc:
        print("PARITY_STOP",json.dumps({"error_type":type(exc).__name__,"rapidapi_requests":client.request_count,
            "direct_attempts":direct_attempts,"completed_pairs":len(report)}),flush=True)
        raise SystemExit(1) from None
    finally:
        client.close()

if __name__=="__main__":
    main()
