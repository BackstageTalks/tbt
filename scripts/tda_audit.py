"""Bounded read-only comparison. Never import inferred player identities."""
import os, re, json, time, sys, tempfile
from collections import Counter
from datetime import datetime, timedelta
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


def verified_result(row, detail, match, order):
    """Only winner-first set scores with independent CDB evidence qualify."""
    if not match.player1_id or not match.player2_id or match.player1_id == match.player2_id:
        return False
    if not row["winner"].get("id") or not row["loser"].get("id") or row["winner"]["id"] == row["loser"]["id"]:
        return False
    scores = [item.get("score") for item in (row, detail) if item.get("score") is not None]
    if not scores or not all(isinstance(s, str) and s == scores[0] for s in scores):
        return False
    sets = scores[0].replace(",", " ").split()
    if not 2 <= len(sets) <= 5 or not all(re.fullmatch(r"[0-7]-[0-7](?:\([0-9]+\))?", s) for s in sets):
        return False
    stats = match.stats or {}
    wins = [0, 0]
    for n, token in enumerate(sets, 1):
        a, b = int(token[0]), int(token[2])
        if sorted((a,b)) not in ([0,6],[1,6],[2,6],[3,6],[4,6],[5,7],[6,7]):
            return False
        if any(stats.get(f"p{i}_set{n}_games") != g for i,g in zip(order, (a,b))):
            return False
        wins[int(a < b)] += 1
    return (a > b and wins[0] in (2,3) and wins[0] > wins[1]
            and stats.get("total_sets") == len(sets)
            and all(stats.get(f"p{i}_sets_won") == count for i,count in zip(order,wins)))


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
PER_PROJECT = 5  # approved ceiling per project and day


def selected(text):
    names = {"TDA" if s in ("main", "") else "TDA_" + s for s in (x.strip() for x in text.split(","))}
    if not names <= set(PROJECTS):
        raise SystemExit("accounts: choose from main,B,BT,D,K,L,M")
    keys = [os.environ.get(k, "").strip() for k in names]
    if not all(keys) or len(set(keys)) != len(keys):
        raise SystemExit("missing or repeated TDA key")
    return [p for p in PROJECTS if p in names]


def snapshot():
    """Verified CDB rows completed yesterday."""
    day = (datetime.now(LOCAL).date() - timedelta(days=1)).isoformat()
    for wait in (30, 60, 120, 240, None):
        try:
            with tempfile.TemporaryDirectory() as d:
                matches, sha = fetch_year(Path(d), int(day[:4]))
            break
        except RuntimeError as exc:
            # Another job may be publishing the CDB. A mismatch that stays is corruption: stop.
            if wait is None:
                raise
            print("AUDIT snapshot not consistent yet, retry in", wait, "s:", exc, flush=True)
            time.sleep(wait)
    rows = [m for m in matches if m.scheduled_at.date().isoformat() == day and m.is_completed]
    print("AUDIT snapshot", day, sha, len(rows), flush=True)
    return day, rows


def run(day, matches, caps):
    result = {}
    seen = set()
    errors = 0
    last = 0
    for project in caps:
        tour, tier = PROJECTS[project]
        c = Counter()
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
                if q != 2 or not verified_result(row, detail, m, order):
                    c["unverified_result"] += 1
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
        result[project] = dict(c, candidates=new)
    return result, errors


def execute(state, chosen, load=snapshot, clock=lambda: datetime.now(LOCAL), run_id="local"):
    """Anything that fails before the claim made no provider call, so the day stays open."""
    now = clock()
    today = now.astimezone(LOCAL).date().isoformat()
    if today in state.data.get("days", {}):
        print("AUDIT already done or reserved today; nothing sent")
        return
    day, rows = load()
    caps = {p: PER_PROJECT if rows else 0 for p in chosen}
    if not state.claim(today, run_id, caps):
        return
    result, errors = run(day, rows, caps) if rows else ({}, 0)
    if not rows:
        print("AUDIT no completed CDB matches yesterday; nothing to compare")
    days = state.data["days"]
    days[today].update(used={p: result.get(p, {}).get("calls", 0) for p in chosen}, report=result)
    for old in sorted(days)[:-40]:
        del days[old]
    state.save()
    if errors:
        raise SystemExit(f"Project failures: {errors}")


def main():
    import argparse
    from tennis_state import State, missed
    p = argparse.ArgumentParser()
    p.add_argument("--accounts", default="main,B,BT,D,K,L,M")
    p.add_argument("--check", action="store_true", help="verify everything, no provider call and no state write")
    a = p.parse_args()
    offline()
    chosen = selected(a.accounts)
    state = State("tda")
    today = datetime.now(LOCAL).date().isoformat()
    if a.check:
        snapshot()
        print("AUDIT check ok", len(chosen), "projects, 0 provider calls, claimed today:",
              today in state.data.get("days", {}))
        return
    execute(state, chosen, run_id=os.environ.get("GITHUB_RUN_ID", "local"))
    if missed(State("nightly"), today):
        raise SystemExit("ALERT: Raptor + API.SH job has no finished report since yesterday")


if __name__ == "__main__":
    main()
