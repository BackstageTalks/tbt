"""Bounded read-only comparison. Never import inferred player identities."""
import os, re, json, time, sys, tempfile
from collections import Counter, defaultdict
from datetime import datetime, timezone, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo
import httpx
import hashlib
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))
from tbt.data.offline_odds import norm_text


def fetch_year(directory, year):
    from propline_nightly_cdb import fetch_current, ReleaseStore, REPOSITORY, RELEASE, MANIFEST, BUNDLE, load_snapshot
    if year == 2026:
        return fetch_current(directory)
    name = f"history-{year}.parquet"
    store = ReleaseStore(REPOSITORY, RELEASE, directory)
    for asset in (name, MANIFEST, BUNDLE):
        store._download_asset(asset)
    files = json.loads((directory / BUNDLE).read_text())["files"]
    for asset in (name, MANIFEST):
        path = directory / asset
        with path.open("rb") as f:
            if (path.stat().st_size != files[asset]["bytes"] or
                    hashlib.file_digest(f, "sha256").hexdigest() != files[asset]["sha256"]):
                raise RuntimeError("CDB checksum mismatch")
    entry = json.loads((directory / MANIFEST).read_text())["years"][str(year)]
    if entry.get("asset", name) != name or entry["sha256"] != files[name]["sha256"]:
        raise RuntimeError("CDB year mismatch")
    return load_snapshot(directory / name), files[name]["sha256"]

PROJECTS = {
    "TDA": ("men", "challenger"),
    "TDA_B": ("women", "challenger"),
    "TDA_BT": ("men", "challenger"),
    "TDA_D": ("men", "itf"),
    "TDA_K": ("women", "itf"),
    "TDA_L": ("women", "itf"),
    "TDA_M": ("women", "challenger"),
}
FIELDS = {"aces": "aces", "double_faults": "double_faults",
          "break_points_won": "return_break_points_converted_count"}


def same(a, b):
    a, b = norm_text(a).split(), norm_text(b).split()
    if min(len(a), len(b)) < 2:
        return 0
    if a == b and min(map(len, a)) > 1:
        return 2
    def forms(parts):
        return {(tuple(parts[1:]), parts[0][0]), (tuple(parts[:-1]), parts[-1][0])}
    return int(any(max(map(len, surname)) >= 3 for surname, initial in forms(a) & forms(b)))


def link(row, matches):
    found = []
    for m in matches:
        if m.tour.lower() != {"men": "atp", "women": "wta"}[row["tour"]]:
            continue
        if m.winner_id not in (m.player1_id, m.player2_id):
            continue
        order = (1, 2) if m.winner_id == m.player1_id else (2, 1)
        quality = min(same(row[role]["name"], getattr(m, f"player{i}_name"))
                      for role, i in zip(("winner", "loser"), order))
        if quality:
            found.append((quality, m, order))
    return found[0] if len(found) == 1 else None


def cells(stats, order):
    for key, field in FIELDS.items():
        for role, i in zip(("winner", "loser"), order):
            v = (stats.get(key) or {}).get(role)
            if isinstance(v, dict):
                v = v.get("won")
            if type(v) is int and v >= 0:
                yield f"p{i}_{field}", v


def offline():
    assert same("Bogo E.", "Eduardo Bogo") == 1
    assert same("Bogo E.", "Eduardo Bogos") == 0
    assert same("Eva Test", "Eva Test") == 2
    assert list(cells({"aces": {"winner": 0, "loser": None}}, (2, 1))) == [("p2_aces", 0)]
    assert len(PROJECTS) == len(set(PROJECTS)) == 7


LOCAL = ZoneInfo("Europe/Bratislava")


def due(created, now):
    local = created.astimezone(LOCAL)
    return (local.hour, local.minute) == (7, 15) and local.date() == now.astimezone(LOCAL).date()


def complete_history(history, now):
    # Check the unfiltered workflow sequence including PR runs back through midnight.
    rows = sorted(history["workflow_runs"],key=lambda r:r["run_number"],reverse=True)
    if not rows or len(rows) != min(100,history["total_count"]):
        raise ValueError("history truncated")
    today = now.astimezone(LOCAL).date()
    selected = []
    expected = rows[0]["run_number"]
    for row in rows:
        if row["run_number"] != expected:
            raise ValueError("missing run")
        expected -= 1
        if datetime.fromisoformat(row["created_at"]).astimezone(LOCAL).date() < today:
            break
        if row["event"] == "workflow_dispatch" and row["head_branch"] == "main":
            selected.append(row)
    else:
        if expected:
            raise ValueError("missing day boundary")
    return dict(total_count=len(selected),workflow_runs=selected)


def zero_proof(run):
    import subprocess
    if (run.get("conclusion") != "failure" or run.get("run_attempt") != 1
            or run.get("head_sha") != os.environ["GITHUB_SHA"]):
        return False
    url = f'repos/{os.environ["GITHUB_REPOSITORY"]}/actions/runs/{int(run["id"])}/attempts/1/jobs'
    data = json.loads(subprocess.check_output(["gh","api",url]))
    job, = data["jobs"]
    if data["total_count"] != 1 or job["status"] != "completed":
        return False
    steps = job["steps"]
    return all([s["conclusion"] for s in steps if s["name"] == name] == [expected]
               for name,expected in [("Validate before reservation","failure"),
                                     ("Reserve audit","skipped"),("Compare only","skipped")])


def dispatch_gate(runs, run_id, now, proof=lambda run: False):
    items = runs["workflow_runs"]
    if (len(items) != runs["total_count"] or len({r["id"] for r in items}) != len(items)
            or len({r["run_number"] for r in items}) != len(items)):
        raise ValueError("Incomplete dispatch history")
    current, = [item for item in items if str(item["id"]) == run_id]
    def stamp(item):
        return datetime.fromisoformat(item["created_at"].replace("Z", "+00:00"))
    local_day = stamp(current).astimezone(LOCAL).date()
    prior = [item for item in items if item["run_number"] < current["run_number"]
             and stamp(item).astimezone(LOCAL).date() == local_day]
    return (due(stamp(current), now) or (bool(prior) and due(stamp(min(prior,key=lambda r:r["run_number"])), now)
            and local_day == now.astimezone(LOCAL).date())) and not any(
        item["run_number"] < current["run_number"] and stamp(item).astimezone(LOCAL).date() == local_day and not proof(item)
        for item in items)


def preflight():
    # Offline inventory check only. Actual subscription entitlements need owner verification.
    caps = json.loads(os.environ.get("TDA_APPROVED_CAPS") or "{}")
    if set(caps) != set(PROJECTS) or any(type(v) is not int or v < 0 for v in caps.values()):
        raise ValueError("Missing or invalid approved per-project caps")
    keys = [os.environ.get(k, "").strip() for k in PROJECTS]
    if not all(keys) or len(set(keys)) != len(keys):
        raise ValueError("Missing or repeated project credential")
    grants = json.loads(os.environ["TDA_DAILY_GRANTS"])
    if set(grants) != set(PROJECTS):
        raise ValueError("unknown quota")
    today = datetime.now(LOCAL).date().isoformat()
    for project, grant in grants.items():
        n = grant["remaining"]
        if grant["day"] != today or grant["authorized"] is not True or type(n) is not int or n < 0:
            raise ValueError("invalid project grant")
        caps[project] = min(5, caps[project], n)
    return caps


def snapshot():
    with tempfile.TemporaryDirectory() as d:
        day = (datetime.now(LOCAL).date() - timedelta(days=1)).isoformat()
        matches, sha = fetch_year(Path(d), int(day[:4]))
        rows = [m for m in matches if m.scheduled_at.date().isoformat() == day and m.is_completed]
        print("AUDIT snapshot", day, sha, len(rows), flush=True)
        if not rows:
            raise RuntimeError("No completed CDB rows yesterday")
        import pickle
        data = pickle.dumps((day, rows))
        Path(os.environ["RUNNER_TEMP"], "tda.snapshot").write_bytes(data)
        with open(os.environ["GITHUB_OUTPUT"], "a") as out:
            print("digest=" + hashlib.sha256(data).hexdigest(), file=out)


def run(validate=False):
    import pickle
    path = Path(os.environ["RUNNER_TEMP"], "tda.snapshot")
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != os.environ.get("SNAPSHOT_DIGEST"):
        raise ValueError("snapshot changed")
    day, matches = pickle.loads(data)
    if day != (datetime.now(LOCAL).date() - timedelta(days=1)).isoformat() or not matches or any(
        not m.is_completed or m.scheduled_at.date().isoformat() != day for m in matches
    ):
        raise ValueError("Empty, stale or invalid snapshot")
    caps = preflight()
    if validate:
        return
    path.unlink()
    seen = set()
    errors = 0
    last = 0
    for project, (tour, tier) in PROJECTS.items():
        c = Counter()
        if not caps[project]:
            print("AUDIT",project,json.dumps(dict(status="quota",calls=0,usable=0,candidates=0,candidates_per_call=None)))
            continue
        def get(endpoint):
            nonlocal last
            if c["calls"] >= caps[project]:
                raise RuntimeError("project cap")
            time.sleep(max(0, last + 6.2 - time.monotonic()))
            last = time.monotonic()
            if (datetime.now(LOCAL).date()-timedelta(days=1)).isoformat() != day:
                raise RuntimeError("day changed")
            c["calls"] += 1
            r = httpx.get("https://api.tennisdatabaseapi.com/v1/" + endpoint,
                          headers={"Authorization": "Bearer " + os.environ[project].strip()},
                          timeout=18, follow_redirects=False)
            if os.getenv("BLINQ_QUOTA_SAMPLE"):
                from tbt.providers.quota_sample import observe
                observe(project, r)
            c["http_" + str(r.status_code)] += 1
            r.raise_for_status()
            payload = r.json()["data"]
            c["empty_responses"] += int(not payload)
            return payload
        try:
            rows = get(f"results/yesterday?tour={tour}&tier={tier}")
            c["rows"] = len(rows)
            targets = []
            for row in rows:
                if (row.get("date") != day or row.get("tour") != tour or
                    row.get("tournament", {}).get("tier") != tier or
                    not row.get("winner") or not row.get("loser") or
                    not re.fullmatch(r"mt_[a-zA-Z0-9]+", row["id"])):
                    continue
                hit = link(row, matches)
                if not hit:
                    continue
                quality, m, order = hit
                c["full" if quality == 2 else "initial"] += 1
                if project == "TDA_L":
                    c["surface_gap"] += int(str(m.surface or "").lower() in ("", "unknown")
                                            and row["tournament"].get("surface") not in (None, "", "unknown"))
                    c["id_pairs"] += int(all(row[k].get("id") for k in ("winner", "loser")))
                    continue
                gaps = sum((m.stats or {}).get(f"p{i}_{f}") is None for i in order for f in FIELDS.values())
                if gaps or project in ("TDA_BT", "TDA_M", "TDA_D", "TDA_K"):
                    targets.append((quality, gaps, row, m, order))
            for q, gaps, row, m, order in sorted(targets, key=lambda x: x[:2], reverse=True):
                if c["calls"] >= caps[project] or c["empty"] >= 2:
                    break
                base = "matches/" + row["id"]
                if project == "TDA_BT":
                    for suffix in ("odds", "moves"):
                        if c["calls"] >= caps[project]:
                            break
                        data = get(base + "/" + suffix) or {}
                        if suffix == "odds":
                            c["closing_pairs"] += int(all(
                                ((data.get("odds") or {}).get("closing") or {}).get(k)
                                for k in ("winner", "loser")))
                        else:
                            c["timed_prices"] += sum(
                                1 for book in data.get("bookmakers") or []
                                for side in ("winner", "loser") for item in book.get(side) or []
                                if item.get("at") and item.get("price"))
                    break
                if project == "TDA_M" or (project == "TDA_D" and not c["profile_attempt"]):
                    pid = row["winner"].get("id") or ""
                    if re.fullmatch(r"pl_[a-zA-Z0-9]+", pid):
                        c["profile_attempt"] += 1
                        profile = get("players/" + pid) or {}
                        c["profiles"] += int(profile.get("id") == pid)
                        c["surface_records"] += len((profile.get("record") or {}).get("by_surface") or {})
                    if project == "TDA_M" or c["calls"] >= caps[project]:
                        continue
                if project == "TDA_K" and not c["point_attempt"]:
                    c["point_attempt"] += 1
                    c["points"] += sum(len(game.get("points") or []) for game in (get(base + "/points") or {}).get("games") or [])
                if not gaps or c["calls"] >= caps[project]:
                    continue
                detail = get(base)
                if not detail:
                    continue
                if detail.get("id") != row["id"] or any(
                    detail[k]["id"] != row[k]["id"] for k in ("winner", "loser")):
                    c["mismatch"] += 1
                    continue
                values = list(cells((detail.get("stats") or {}).get("match") or {}, order))
                c["empty"] += int(not values)
                for field, value in values:
                    identity = (m.match_id, field)
                    if identity in seen:
                        continue
                    seen.add(identity)
                    old = (m.stats or {}).get(field)
                    if old is None:
                        c[("candidate_" if q == 2 else "review_") + field[3:]] += 1
                    else:
                        c["equal" if old == value else "conflict"] += 1
        except (httpx.HTTPError, TimeoutError):
            print("AUDIT", project, json.dumps(dict(c,status="failure")), flush=True)
            raise RuntimeError("Provider outcome uncertain; stop") from None
        except Exception as exc:
            errors += 1
            c["error_" + type(exc).__name__] += 1
        new = sum(v for k,v in c.items() if k.startswith("candidate_"))
        print("AUDIT", project, json.dumps(dict(c, usable=c["full"], candidates=new,
              conflicts=c["conflict"], empty_responses=c["empty_responses"],
              candidates_per_call=new/c["calls"] if c["calls"] else None,
              status="failure" if any(k.startswith("error_") for k in c) else
                     "data" if new else "no_new_data")), flush=True)
    if errors:
        raise RuntimeError("Project failures: " + str(errors))


if __name__ == "__main__":
    offline()
    if sys.argv[1] == "gate":
        allowed = dispatch_gate(complete_history(json.load(sys.stdin),datetime.now(LOCAL)), os.environ["GITHUB_RUN_ID"], datetime.now(LOCAL), zero_proof)
        print("collect=" + str(allowed).lower())
        sys.exit(0)
    {"validate": lambda: run(True), "preflight": preflight, "offline": lambda: None, "snapshot": snapshot, "run": run}[sys.argv[1]]()
