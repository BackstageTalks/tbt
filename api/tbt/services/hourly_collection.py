"""Roll up verified hourly collector evidence for the private Admin diagnostics."""
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import json

from .collection_yield import verified_ids, verified_stat_ids, TARGETS, IMPORTANCE, STATS, MARKETS, PBP, PRIVATE_EXTRAS_EXPECTED
from azure.core.exceptions import ResourceExistsError
from tbt.services.media_storage import _blob_service, _container_name

PREFIX = "admin/hourly-collection/"
PHASES = {"primary": "statistics_readback.json", "fallback": "extras_readback.json"}
VERIFIED = {"VERIFIED", "VERIFIED_NO_NEW_FIELDS", "VERIFIED_NO_NEW_MARKERS"}


def build_run(root, run_id, attempt, ended_at, fallback_expected, primary_mode="statistics"):
    # A direct hourly extras run is labelled "primary" by the workflow, but its
    # proof is the extras read-back, not the statistics one.
    def read(name):
        path = root / name
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}

    phases = {}
    for phase, readback_name in PHASES.items():
        if phase == "fallback" and (not fallback_expected or primary_mode == "extras"):
            # Never count the same extras read-back twice in one run.
            continue
        extras = phase == "fallback" or primary_mode == "extras"
        readback_name = PHASES["fallback"] if extras else readback_name
        observed = read(f"hourly_{phase}_collection.json")
        readback = read(readback_name)
        attempts = observed.get("attempts")
        endpoints = observed.get("endpoints", {})
        verified = (
            attempts is not None
            and attempts == sum(sum(counts.values()) for counts in endpoints.values())
            and readback.get("status") in VERIFIED
        )
        if not extras:
            ids = verified_stat_ids(read("statistics_expected.json"), readback)
        else:
            ids = verified_ids(read(PRIVATE_EXTRAS_EXPECTED).get("markers"), readback.get("persisted_matches"))
        phases[phase] = {
            "match_keys": ids,
            **observed,
            "kind": "extras" if extras else "statistics",
            "verified": verified,
            "gain": ({
                "new_matches": 0,
                "enriched_matches": readback["persisted_enriched_matches"],
                "fields": readback["persisted_new_values_by_field"],
                "extras_markers": 0,
                "paid_fields": observed["paid_statistic_values"],
            } if not extras else {
                "new_matches": 0,
                "enriched_matches": readback["persisted_matches"],
                "fields": {},
                "extras_markers": readback["persisted_new_marker_count"],
                "paid_fields": 0,
            }) if verified else None,
        }
    historical = read("historical_collection.json")
    if historical.get("run_id") == run_id:
        phases.update(historical["phases"])
    run = {"cohorts": historical.get("cohorts", {}) if historical.get("run_id") == run_id else {},
           "schema": 1, "run_id": run_id, "attempt": attempt,
           "ended_at": ended_at.isoformat(), "phases": phases}
    run["totals"] = aggregate([run])
    return run


def aggregate(runs):
    endpoints = defaultdict(Counter)
    fields, conflicts, rejections, totals = (Counter() for _ in range(4))
    match_keys = set()
    ids_complete = True
    yield_counts = defaultdict(Counter)
    incomplete = 0
    by_phase = defaultdict(Counter)
    for run in runs:
        phases = run["phases"]
        incomplete += any(not phase["verified"] for phase in phases.values())
        for name, phase in phases.items():
            kind = ("historical" if name.startswith("historical_")
                    else "fallback" if phase.get("kind") == "extras" else name)
            bucket = by_phase[kind]
            bucket["attempts"] += phase.get("attempts", 0)
            totals["attempts"] += phase.get("attempts", 0)
            conflicts.update(phase.get("conflicts", {}))
            rejections.update(phase.get("rejections", {}))
            for endpoint, counts in phase.get("endpoints", {}).items():
                endpoints[endpoint].update(counts)
            if phase["verified"]:
                gain = phase["gain"]
                keys = phase.get("match_keys")
                if keys is None and gain["enriched_matches"]:
                    ids_complete = False
                match_keys.update(keys or [])
                if "endpoint_gains" in phase:
                    for endpoint, counts in phase.get("endpoints", {}).items():
                        purposes = ("serve", "bp", "ace_df") if endpoint == STATS else ("extras",) if endpoint in (PBP, MARKETS) else ("identity",)
                        for name in purposes:
                            item = yield_counts[endpoint, name]
                            item["calls"] += sum(counts.values())
                            item["units"] += phase["endpoint_gains"].get(endpoint, {}).get(name, 0)
                totals["verified_attempts"] += phase["attempts"]
                bucket["verified_attempts"] += phase["attempts"]
                bucket["fields"] += sum(gain["fields"].values())
                bucket["paid_fields"] += gain["paid_fields"]
                bucket["extras_markers"] += gain["extras_markers"]
                fields.update(gain["fields"])
                for key in ("new_matches", "enriched_matches", "extras_markers", "paid_fields"):
                    totals[key] += gain[key]
    denominator = totals["verified_attempts"]
    statistics = by_phase.get("primary", Counter()) + by_phase.get("historical", Counter())
    extras = by_phase.get("fallback", Counter())
    statistics_attempts = statistics["verified_attempts"]
    extras_attempts = extras["verified_attempts"]
    phase_totals = {k: {**dict(v), "paid_fields_per_1000":
                        1000 * v["paid_fields"] / v["verified_attempts"] if v["verified_attempts"] else None}
                    for k, v in by_phase.items()}
    return {
        "unique_enriched_matches": len(match_keys) if ids_complete else None,
        "enriched_matches": len(match_keys) if ids_complete else None,
        "endpoint_yield": [{"endpoint": ep, "purpose": name, **v,
                            "yield": v["units"]/v["calls"] if v["calls"] else None,
                            "target": TARGETS.get(name), "importance": IMPORTANCE.get(name)}
                           for (ep, name), v in sorted(yield_counts.items())],
        "runs": len(runs), "incomplete_runs": incomplete,
        **{key: totals[key] for key in ("attempts", "verified_attempts", "new_matches",
                                        "extras_markers", "paid_fields")},
        "fields": dict(fields), "conflicts": dict(conflicts), "rejections": dict(rejections),
        "by_phase": phase_totals,
        "statistics_paid_fields_per_1000": 1000 * statistics["paid_fields"] / statistics_attempts if statistics_attempts else None,
        "extras_markers_per_1000_extras_attempts": 1000 * extras["extras_markers"] / extras_attempts if extras_attempts else None,
        "endpoints": {endpoint: dict(counts) for endpoint, counts in endpoints.items()},
        "fields_per_1000": 1000 * sum(fields.values()) / denominator if denominator else None,
        "paid_fields_per_1000": 1000 * totals["paid_fields"] / denominator if denominator else None,
        "extras_markers_per_1000": 1000 * totals["extras_markers"] / denominator if denominator else None,
    }


def publish_run(run):
    # A stable key makes the same GitHub attempt immutable even across UTC midnight.
    name = f'{PREFIX}{int(run["run_id"])}-{int(run["attempt"])}.json'
    with _blob_service() as service:
        blob = service.get_blob_client(_container_name(), name)
        try:
            blob.upload_blob(json.dumps(run), overwrite=False)
        except ResourceExistsError:
            pass


def load_overview(now=None):
    now = now or datetime.now(timezone.utc)
    start = now - timedelta(days=14)
    with _blob_service() as service:
        container = service.get_container_client(_container_name())
        names = [item.name for item in container.list_blobs(name_starts_with=PREFIX)
                 if item.last_modified >= start]

        def load(name):
            return json.loads(container.download_blob(name, max_concurrency=1).readall())

        with ThreadPoolExecutor(max_workers=12) as pool:
            recent = [run for run in pool.map(load, names)
                      if start <= datetime.fromisoformat(run["ended_at"]) <= now]
    recent.sort(key=lambda run: run["ended_at"], reverse=True)
    return {
        "available": True, **aggregate(recent),
        "cohorts": next((run["cohorts"] for run in recent if run.get("cohorts")), {}),
        "recent": [{"ended_at": run["ended_at"], "run_id": run["run_id"],
                    "attempt": run["attempt"], **{key: run["totals"][key]
                    for key in ("attempts", "incomplete_runs")}} for run in recent[:12]],
    }
