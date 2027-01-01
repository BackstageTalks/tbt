"""Read-only external scheduler audit. Never dispatch jobs or replay provider requests."""
import hashlib
import json
import os
import subprocess
import time
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

SK = ZoneInfo("Europe/Bratislava")
UTC = timezone.utc
ALL = range(24)
# Local wall clocks. Generate from UTC so both DST transitions are represented.
PLANS = [
    ("HBT2", "daily", [41], [6, 15]), ("HBT2", "daily", [1], [22]),
    ("TTBT2", "hourly", [15], range(6, 21)),
    ("TTBT2", "hourly", [45], range(8, 23)),
    ("TTBT2", "hourly", [0], [0, *range(10, 24)]),
    ("TTBT2", "settle", [8, 38], ALL),
    ("tbt", "live-radar", range(0, 60, 5), ALL),
    ("tbt", "account-inactivity", [30], [8]),
    ("tbt", "match-status", range(0, 60, 10), ALL),
    ("tbt", "api-yield-daily", [20], [22]),
    ("tbt", "cdb-fill", [5], range(12, 23)), ("tbt", "cdb-fill", [5], [1, 2, 3]),
    ("tbt", "intraday-refresh", [15], [8, 10, 12, 15, 18]),
    ("tbt", "matchstat-daily", [10], [9]), ("tbt", "morning-refresh", [15], [4]),
    ("tbt", "propline-odds-snapshots", [6], ALL),
    ("tbt", "pulse-sk-offer", [50], [4]), ("tbt", "pulse-sk-offer", [0], [15]),
    ("tbt", "tennis-nightly", [40], [10]),
    ("tbt", "propline-evening-odds", [0], [23]),
    ("tbt", "odds-snapshot", [0, 30], ALL),
]
DATA = "tbt-data"


def slots(now, hours=4):
    end = now.astimezone(UTC).replace(second=0, microsecond=0) - timedelta(minutes=5)
    for i in range(hours * 60):
        slot = end - timedelta(minutes=i)
        local = slot.astimezone(SK)
        for repo, workflow, minutes, clocks in PLANS:
            clock = slot if workflow == "api-yield-daily" else local
            if clock.hour in clocks and clock.minute in minutes:
                yield repo, workflow, slot


def get(repo, path, *, binary=False):
    # Only the fixed private repository receives the data credential.
    env = os.environ.copy()
    private = env.pop("DATA_TOKEN", "")
    if repo == DATA and env.get("GITHUB_ACTIONS"):
        if not private:
            raise RuntimeError("Missing archive credential")
        env["GH_TOKEN"] = private
    cmd = ["gh", "api", f"repos/BackstageTalks/{repo}/{path}"]
    if binary:
        cmd.extend(["-H", "Accept: application/octet-stream"])
    for delay in (0, 2, 5):
        if delay:
            time.sleep(delay)
        try:
            result = subprocess.run(cmd, capture_output=True, timeout=45, env=env, check=True)
            return result.stdout if binary else json.loads(result.stdout)
        except (ValueError, subprocess.SubprocessError):
            if delay == 5:
                raise RuntimeError("GitHub read failed") from None


@lru_cache(maxsize=None)
def runs(repo, workflow, since):
    event = ("repository_dispatch" if workflow in ("odds-snapshot", "propline-evening-odds")
             else "workflow_dispatch")
    path = (f"actions/workflows/{workflow}.yml/runs?branch=main&event={event}"
            f"&created=%3E%3D{since:%Y-%m-%dT%H:%M:%SZ}&per_page=100")
    result = {}
    for page in range(1, 6):
        batch = get(repo, path + f"&page={page}")["workflow_runs"]
        result.update({r["id"]: r for r in batch})
        if len(batch) < 100:
            return list(result.values())
    raise RuntimeError("Incomplete Actions inventory")


def stamp(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def match(records, slot, now):
    found = [r for r in records if 0 <= (stamp(r["created_at"]) - slot).total_seconds() < 180]
    if len(found) != 1:
        return ("missing" if not found else "multiple"), None
    run = found[0]
    if run["status"] != "completed":
        return ("stalled" if now - slot > timedelta(minutes=100) else "pending"), run
    return run["conclusion"], run


@lru_cache(maxsize=None)
def directory(path):
    rows = get(DATA, "contents/" + path)
    return {r["name"] for r in rows if r["type"] == "file" and r["size"] > 0}


def asset(meta, name):
    item, = [x for x in meta["assets"] if x["name"] == name]
    raw = get(DATA, "releases/assets/" + str(int(item["id"])), binary=True)
    if len(raw) != item["size"] or "sha256:" + hashlib.sha256(raw).hexdigest() != item["digest"]:
        raise ValueError("archive integrity")
    return json.loads(raw)


def protected_skip(run):
    path = f"actions/runs/{run['id']}/attempts/{run['run_attempt']}/jobs?per_page=100"
    jobs = get("tbt", path)["jobs"]
    auto, = [j for j in jobs if j["name"] == "auto"]
    steps = {step["name"]: step["conclusion"] for step in auto["steps"]}
    return (auto["conclusion"] == "success"
            and steps.get("Check provider window and morning publication") == "success"
            and steps.get("Report skipped collection") == "success"
            and steps.get("Collect and verify under the canonical writer lock") == "skipped")


def proof(workflow, slot, run):
    suffix = f"{run['id']}-{run['run_attempt']}"
    if workflow == "odds-snapshot":
        local = slot.astimezone(SK)
        if (local.hour, local.minute) in ((5, 30), (6, 0)):
            return True  # deliberate morning protection
        names = directory(f"data/odds-snapshot/v1/{slot:%Y/%m/%d}")
        return f"{slot:%H%M}.json.gz" in names
    if workflow == "propline-odds-snapshots":
        start = stamp(run["run_started_at"])
        names = directory(f"research/propline-odds-snapshots/{start:%Y-%m-%d}")
        return any(name.endswith("-" + suffix + ".json.gz") for name in names)
    if workflow == "cdb-fill":
        meta = get(DATA, "releases/tags/blinq-cdb-fill-auto-" + suffix)
        return (meta.get("immutable") is True and not meta["draft"]
                and asset(meta, "statistics_readback.json")["status"]
                in ("VERIFIED", "VERIFIED_NO_NEW_FIELDS"))
    return True


def feed_ok(feed, now):
    generated = stamp(feed["generated_at"]).astimezone(SK)
    return (generated.date() == now.astimezone(SK).date() and generated <= now
            and any(isinstance(feed.get(k), list) and feed[k] for k in (
                "top_daily_picks", "prime_picks", "value_picks", "ace_picks",
                "sg_picks", "doubles_picks")))


def audit(now, hours=4):
    since = now - timedelta(hours=hours, minutes=6)
    errors = []
    for repo, workflow, slot in slots(now, hours):
        label = f"{repo}/{workflow} {slot:%Y-%m-%d %H:%M} UTC"
        try:
            state, run = match(runs(repo, workflow, since), slot, now)
            if state == "pending":
                continue
            if run:
                label += f" run {run['id']}"
            if state != "success":
                errors.append(f"{label} {state}")
            elif workflow == "cdb-fill" and protected_skip(run):
                print(f"{label} protected skip, no collection")
            elif not proof(workflow, slot, run):
                errors.append(f"{label} missing evidence")
        except Exception as exc:
            errors.append(f"{label} verification failed ({type(exc).__name__})")
    if now.astimezone(SK).hour >= 8:
        try:
            if not feed_ok(asset(get(DATA, "releases/tags/tbt-predictions-v1"), "feed.json"), now):
                errors.append("stale daily feed or zero picks")
        except Exception as exc:
            errors.append(f"feed verification failed ({type(exc).__name__})")
    return errors


if __name__ == "__main__":
    problems = audit(datetime.now(UTC))
    for problem in problems:
        print("::error::" + problem)
    print(f"Scheduler checks completed, incidents={len(problems)}")
    raise SystemExit(bool(problems))
