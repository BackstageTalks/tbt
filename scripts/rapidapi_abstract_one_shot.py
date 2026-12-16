"""One-request, read-only RapidAPI transport check on existing Tennis Abstract CDB pilot."""
import argparse
import json
import re
from pathlib import Path
from dataclasses import replace
import apish_cdb_pilot as pilot

HOST = "tennis-abstract-api-by-api-sh.p.rapidapi.com"
PATH = "/tennisabstract/v1/matches"
MAX_REQUESTS = 1

def get_adapter(client, observed):
    def get(_key, name, tour):
        params = {"player": name, "tour": tour, "limit": 500, "raw": 0}
        if tour == "wta":
            params["career"] = "true"
        try:
            payload = client._get(PATH, params=params)
        except Exception as exc:
            observed["error_type"] = type(exc).__name__
            match = re.search(r"HTTP (\d{3})", str(exc))
            if match:
                observed["http_status"] = int(match.group(1))
            raise pilot.Stop("transport_or_budget_refusal") from None
        if not isinstance(payload, dict) or payload.get("success") is False:
            return None, "unexpected_response"
        rows = payload.get("matches")
        if not isinstance(rows, list) or len(rows) > 500:
            return None, "unexpected_response"
        observed["rows_on_page"] = len(rows)
        observed["has_next_page"] = payload.get("next_offset") is not None
        return payload, "ok"
    return get

def selftest():
    class Fake:
        def _get(self, path, params):
            assert path == PATH and params == {"player":"Test Player", "tour":"wta", "limit":500, "raw":0, "career":"true"}
            return {"matches":[{}]*500, "next_offset":500, "credits_used":1}
    observed = {}
    payload, state = get_adapter(Fake(), observed)("unused", "Test Player", "wta")
    assert state == "ok" and len(payload["matches"]) == 500
    assert observed == {"rows_on_page":500, "has_next_page":True}
    class Bad:
        def _get(self, *args, **kwargs):
            return {"matches":[{}]*501}
    assert get_adapter(Bad(), {})("", "Test Player", "atp")[1] == "unexpected_response"
    print("OFFLINE_TRANSPORT_TEST_PASSED")

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--selftest", action="store_true")
    parser.add_argument("--history", type=Path)
    args = parser.parse_args()
    if args.selftest:
        selftest()
        return
    if not args.history:
        raise SystemExit("read-only CDB required")
    from tbt.config import settings
    from tbt.providers.rapidapi import RapidTennisClient
    rows = pilot.load(args.history, 2015)
    if not rows or not pilot.choose(rows, 1):
        raise SystemExit("no CDB gap candidates")
    cfg = replace(settings, rapidapi_host=HOST, rapidapi_base_url="https://" + HOST)
    client = RapidTennisClient(cfg)
    client.request_limit = MAX_REQUESTS
    client.retry_attempts = 1
    if client.request_budget is None:
        raise SystemExit("shared reservation required")
    quota = {}
    def receipt(response):
        for name, value in response.headers.items():
            if re.fullmatch(r"x-ratelimit-[a-z0-9-]+-(limit|remaining|reset)", name.lower()) and re.fullmatch(r"\d{1,15}", value):
                quota[name.lower()] = int(value)
    client.client.event_hooks["response"].append(receipt)
    observed = {}
    try:
        try:
            result = pilot.run(rows, "unused", 1, get_adapter(client, observed))
        except Exception as exc:
            print("ABSTRACT_RAPIDAPI_PILOT_ERROR", type(exc).__name__, "requests", client.request_count)
            raise SystemExit(1) from None
        # Aggregates only: no player names, source data, CDB rows, credentials.
        keep = ("calls","credits","stopped","counts","new_values_per_call","filled_matches_per_call","filled_by_group","values_by_field","invalid_by_reason","source_rows_by_level")
        output = {k:result[k] for k in keep if k in result}
        output.update(observed)
        output.update(requests=client.request_count, quota_headers=quota, cdb_writes=0, limit=500)
        print("ABSTRACT_RAPIDAPI_PILOT_AGGREGATE", json.dumps(output, sort_keys=True))
        if client.request_count != 1 or result["calls"].get("ok") != 1 or result["stopped"] or not observed.get("rows_on_page"):
            raise SystemExit(1)
    finally:
        client.close()

if __name__ == "__main__":
    main()
