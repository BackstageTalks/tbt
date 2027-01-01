"""Best-effort runner-local snapshots. Never send requests from provider paths."""
import json
import os
import time
from pathlib import Path

HOSTS = {"tennisapi1.p.rapidapi.com": "pro",
         "tennis-api-atp-wta-itf.p.rapidapi.com": "matchstat"}


ASH_SLOTS = ("B", "BT", "D", "K", "L", "M")
MATCHSTAT = ("Main", *ASH_SLOTS, "HBTBT", "TTTBT")
# Public configuration names only.
TENNIS_ACCOUNTS = {
    "ASH" + ("_" + slot if slot else ""): "ash" + slot
    for slot in ("", *ASH_SLOTS)
}
PULSE_FREE_POOLS = {
    "pulseTennisTipsport": "PulseScore · Tenis Tipsport",
    "pulseTennisFortuna": "PulseScore · Tenis Fortuna",
    "pulseTennisNike": "PulseScore · Tenis Niké",
    "pulseFallback": "PulseScore · náhradný spoločný kľúč (tenis)",
}
POOLS = (*HOSTS.values(), "pulse", *PULSE_FREE_POOLS, "prop", "propB", "propM", "propK", "propD", "propL", "propBT",
         *("matchstat" + k for k in MATCHSTAT), *TENNIS_ACCOUNTS.values())


def observe(source, response, *, account=None):
    try:
        if not os.getenv("RUNNER_TEMP") or not (os.getenv("BLINQ_QUOTA_SAMPLE") or os.getenv("BLINQ_API_USAGE_SPOOL")):
            return
        if source in HOSTS and "network_stream" not in response.extensions:
            return
        pool = TENNIS_ACCOUNTS.get(source, HOSTS.get(source, source))
        if pool == "matchstat":
            if account not in MATCHSTAT:
                return
            pool += account
        if pool not in POOLS:
            return
        prefix = "X-Daily-" if pool.startswith("prop") else "x-ratelimit-requests-"

        lowercase = source in HOSTS or pool in TENNIS_ACCOUNTS.values()

        def number(field):
            raw = str(response.headers.get(prefix + (field.lower() if lowercase else field)))
            return int(raw) if raw.isdecimal() and len(raw) <= 9 else None

        sample = dict(at=int(time.time()), status=getattr(response, "status_code", None) or response.status,
                      limit=number("Limit"), left=number("Remaining"))
        if pool.startswith("prop"):
            reset = str(response.headers.get("X-Daily-Reset"))
            if reset.isdecimal() and len(reset) == 10 and sample["at"] < int(reset) <= sample["at"] + 86400:
                sample["reset"] = int(reset)
        _stage(pool, sample)
    except Exception:
        pass  # Telemetry cannot affect collection.


def _stage(pool, sample):
    path = Path(os.environ["RUNNER_TEMP"]) / ("quota-" + pool + ".json")
    tmp = path.with_suffix("." + str(os.getpid()))
    with os.fdopen(os.open(tmp, os.O_CREAT | os.O_WRONLY | os.O_TRUNC, 0o600), "w") as stream:
        json.dump(sample, stream)
    tmp.replace(path)


def matchstat_timeout(key):
    try:
        if not key or not os.getenv("RUNNER_TEMP") or not (os.getenv("BLINQ_QUOTA_SAMPLE") or os.getenv("BLINQ_API_USAGE_SPOOL")):
            return
        for slot in MATCHSTAT:
            name = "MATCHSTAT_RAPIDAPI_KEY" if slot == "Main" else "RAPIDAPI_KEY_" + slot
            if key == os.getenv(name, "").strip():
                _stage("matchstat" + slot, dict(at=int(time.time()), status=None,
                       limit=None, left=None, error="timeout"))
                break
    except Exception:
        pass  # A telemetry failure must not mask a provider timeout.


def efficiency(rows, provider):
    attempts = {r["id"]: r for r in rows if r["provider"] == provider and not r["cache_hit"]}
    if not attempts or any(r["outcome"] == "unknown" for r in attempts.values()):
        return None
    return [len(attempts), sum(r["outcome"] in ("data", "unchanged") for r in attempts.values())]


def verified_gain(report):
    totals = report["totals"]
    count = totals["verified_attempts"]
    if not count or totals["incomplete_runs"] or totals["attempts"] != count:
        return None
    counts = [n for values in totals["endpoints"].values() for n in values.values()]
    data = sum(n for values in totals["endpoints"].values()
               for key, n in values.items() if key.endswith("_data"))
    return dict(at=int(time.time()), calls=count, fields=sum(totals["fields"].values()),
                nonempty=data if sum(counts) == count else None)


def stage_gain(report):
    # Private runner temp only. Never extend the public workflow summary.
    if not os.getenv("BLINQ_API_USAGE_SPOOL") or not os.getenv("RUNNER_TEMP"):
        return
    gain = verified_gain(report)
    if gain:
        path = Path(os.environ["RUNNER_TEMP"]) / "quota-gain.json"
        with os.fdopen(os.open(path, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600), "w") as stream:
            json.dump(gain, stream)


def publish():
    data = {}
    for pool in POOLS:
        path = Path(os.environ["RUNNER_TEMP"]) / ("quota-" + pool + ".json")
        if path.exists():
            data[pool] = json.loads(path.read_text())
    if data and os.getenv("BLINQ_API_USAGE_SPOOL"):
        try:
            from tbt.providers.api_usage_ledger import read_usage, _PROVIDER
            rows = read_usage(os.environ["BLINQ_API_USAGE_SPOOL"])
            for host, pool in HOSTS.items():
                if pool in data:
                    data[pool]["quality"] = efficiency(rows, _PROVIDER[host])
        except Exception:
            pass
    gain = Path(os.environ["RUNNER_TEMP"]) / "quota-gain.json"
    if gain.exists():
        data["gain"] = json.loads(gain.read_text())
    if data:
        import httpx
        httpx.post("https://agreeable-sky-011a7fe10.7.azurestaticapps.net/api/v1/internal/quota-samples",
                   headers={"X-Blinq-Worker-Token": os.environ["QUOTA_TOKEN"]},
                   json=data, timeout=8).raise_for_status()
    else:
        print("Private quota snapshot skipped (no observations)")


if __name__ == "__main__":
    try:
        publish()
    except Exception as exc:
        raise SystemExit(f"Private quota snapshot unavailable ({type(exc).__name__})") from None


def record_history_header(client, reserve):
    """Report the first and boundary observations, per client, without attribution."""
    try:
        if os.getenv("BLINQ_SHARED_API_BUDGET_PURPOSE") != "history":
            return
        left = client.rate_limit_remaining
        if type(left) is not int or type(client.request_count) is not int:
            return
        current = (client.request_count, left)
        previous = getattr(client, "_history_last_header", None)
        first = getattr(client, "_history_first_header", None)
        if first is None:
            first = client._history_first_header = current
        client._history_last_header = current
        if previous is not None and left > reserve:
            return
        evidence = {
            "first_call": first[0], "first_remaining": first[1],
            "previous_call": previous[0] if previous else None,
            "previous_remaining": previous[1] if previous else None,
            "call": current[0], "remaining": left, "reserve": reserve,
            "shortfall": max(0, reserve - left),
            "header_drop_minus_client_attempts": first[1] - left - (current[0] - first[0]),
        }
        print("BLINQ_HISTORY_HEADER " + json.dumps(evidence, sort_keys=True), flush=True)
    except Exception:
        # Diagnostic failures must never cause a retry or alter a budget stop.
        return
