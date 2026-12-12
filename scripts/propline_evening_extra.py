"""Single evening queue for independently authorized B/M accounts. No CDB writer."""
import base64
import gzip
import json
import os
import time
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import propline_nightly_closeout as night
import propline_evening_odds as odds


def store(path, obj):
    raw = gzip.compress(json.dumps(obj, sort_keys=True).encode(), mtime=0)
    body = json.dumps({"message": "research: evening PropLine receipt",
                       "content": base64.b64encode(raw).decode()}).encode()
    night.github(path, "PUT", body)
    for delay in (1, 2, 4, 8):
        saved = night.github(path, optional=True)
        if saved and saved["sha"] == night.blob_sha(raw) and saved["size"] == len(raw):
            return
        time.sleep(delay)
    raise RuntimeError("private receipt verification failed")


def board(day, run):
    path = f"{night.ROOT}/{day}/{run}-batch-0000.json.gz"
    obj = night.github(path)
    raw = base64.b64decode(obj["content"])
    if night.blob_sha(raw) != obj["sha"]:
        raise RuntimeError("unverified board")
    data = json.loads(gzip.decompress(raw))
    if data["day_utc"] != day or data["run_id"] != run:
        raise RuntimeError("wrong board")
    return odds._events(next(r["payload"] for r in data["records"] if r["stage"] == "odds_bulk"))


def identity(e):
    return (odds._norm(e.get("home_team")), odds._norm(e.get("away_team")),
            odds._stamp(e.get("commence_time") or e.get("start_time")))


def quotes(e):
    return {(group["bookmaker"], group["market_name"], json.dumps(pair, sort_keys=True))
            for book in e.get("bookmakers") or [] if isinstance(book, dict)
            for group in odds._single_book_quotes(e, book)[0]
            for pair in group.get("verified_pairs", []) + group.get("verified_single_prices", [])}


def candidates(events, now):
    unique, rejected = {}, set()
    for e in events:
        if not isinstance(e, dict) or not str(e.get("id") or "").isdecimal():
            continue
        i = str(e["id"])
        a, b, start = identity(e)
        if (not a or not b or a == b or not start or start <= now or quotes(e)
                or (i in unique and identity(unique[i]) != identity(e))):
            rejected.add(i)
        unique[i] = e
    return sorted((e for i, e in unique.items() if i not in rejected),
                  key=lambda e: identity(e)[2])


def accounts(env):
    keys = {k: env.get("PROPL" + suffix, "").strip()
            for k, suffix in (("A", ""), ("B", "_B"), ("M", "_M"))}
    return {k: v for k, v in keys.items() if k != "A" and v
            and list(keys.values()).count(v) == 1}


def fetch(key, eid):
    req = Request(odds.event_odds_url(eid), headers={"X-API-Key": key, "Accept": "application/json"})
    with urlopen(req, timeout=20) as response:
        left = int(response.headers["X-Daily-Remaining"])
        reset = int(response.headers["X-Daily-Reset"])
        raw = response.read(odds.MAX_RESPONSE + 1)
        if len(raw) > odds.MAX_RESPONSE:
            raise ValueError("oversized")
        return json.loads(raw), left, reset


def collect(events, keys, day, save):
    stats = {k: dict(attempts=0, remaining=None, reset=None, nonempty=0, empty=0,
                     unique_quotes=0, matched_rows=0, verified_cells=0, stop="")
             for k in keys}
    batches = {k: [] for k in keys}
    queue = list(keys)
    misses = 0
    reason = "queue_exhausted"
    try:
        for e in events:
            if not queue:
                break
            if misses >= 20:
                reason = "zero_yield_20"
                break
            time.sleep(1)
            now = night.now()
            if now.date().isoformat() != day or not night.allowed(now) or any(
                    s["reset"] is not None and now.timestamp() >= s["reset"] - 300
                    for s in stats.values()):
                reason = "cutoff"
                break
            if identity(e)[2] <= now:
                continue
            k = queue.pop(0)
            s = stats[k]
            s["attempts"] += 1
            eid = str(e["id"])
            try:
                detail, left, reset = fetch(keys[k], eid)
                # Cached responses may repeat the counter. Charge every attempt
                # locally even when the provider does not decrement its header.
                previous = s.get("reported_remaining")
                s.update(reported_remaining=left, reported_reset=reset)
                if (not 0 <= left <= 1000 or
                        (previous is not None and left < previous - 1) or
                        reset <= now.timestamp() + 300 or s["reset"] not in (None, reset)):
                    reason = "quota_anomaly"
                    break
                budget = 1000 if s["remaining"] is None else s["remaining"]
                s.update(remaining=min(left, budget - 1, 1000 - s["attempts"]), reset=reset)
                valid = (isinstance(detail, dict) and str(detail.get("id")) == eid
                         and identity(detail) == identity(e) and identity(e)[2] > night.now())
                count = len(quotes(detail)) if valid else 0
                s["nonempty" if valid and detail.get("bookmakers") else "empty"] += 1
                s["unique_quotes"] += count
                misses = 0 if count else misses + 1
                batches[k].append(dict(event_id=eid, captured_at=night.now().isoformat(),
                                       usable_quotes=count, identity_verified=valid, payload=detail))
            except HTTPError as exc:
                reason = f"http_{exc.code}"
                break
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                reason = "transport_or_invalid_response"
                break
            if len(batches[k]) >= 25:
                save(k, s["attempts"], batches[k])
                batches[k] = []
            if s["remaining"] and s["attempts"] < 1000:
                queue.append(k)
            else:
                s["stop"] = "limit"
    finally:
        for k, s in stats.items():
            if batches[k]:
                save(k, s["attempts"], batches[k])
            s["stop"] = s["stop"] or reason
            s["quotes_per_attempt"] = s["unique_quotes"] / max(1, s["attempts"])
            save(k, "summary", s)
            print(json.dumps({"lane": k, **s}), flush=True)
    return stats


def main():
    if night.REPO != "BackstageTalks/tbt-data" or not night.TOKEN:
        raise RuntimeError("private storage required")
    now = night.now()
    day = now.date().isoformat()
    run = os.environ["GITHUB_RUN_ID"]
    attempt = os.environ["GITHUB_RUN_ATTEMPT"]
    source = os.getenv("BOARD_RUN") or run
    if not source.isdecimal() or not night.allowed(now):
        raise RuntimeError("invalid source or cutoff")
    root = f"research/propline-evening-extra/{day}"
    raw = board(day, source)
    if source == run:
        state = json.loads(Path("reports/propline_a.json").read_text())
        result = json.loads(Path("reports/propline_cdb_gapfill_report.json").read_text())
        cells = result.get("readback", {}).get("added_values", 0)
        unique = {(str(e["id"]), q) for e in raw if isinstance(e, dict)
                  and e.get("id") and identity(e)[2] and identity(e)[2] > now for q in quotes(e)}
        receipt = dict(lane="A", attempts=state["calls"], remaining=state["remaining"],
                       reset=state.get("reset_at"), stop=state["reason"],
                       nonempty=state.get("nonempty", 0), empty=state.get("empty", 0),
                       matched_rows=result["counts"].get("matches_staged", 0),
                       verified_cells=cells, unique_quotes=len(unique),
                       cells_per_attempt=cells / max(1, state["calls"]))
        store(f"{root}/A/{run}-{attempt}/summary.json.gz", receipt)
        print(json.dumps(receipt), flush=True)
    keys = accounts(os.environ)
    for k in ("B", "M"):
        if k not in keys:
            print(f"::warning::Lane {k} missing or duplicate")
    if not keys:
        return
    events = candidates(raw, now)
    # A single immutable claim reserves the entire day's ceiling, even on a crash.
    claim = root + "/claim.json.gz"
    if night.github(claim, optional=True):
        print("::warning::Daily allocation already claimed")
        return
    store(claim, dict(run=run, attempt=attempt, source=source, lanes=list(keys)))
    print("Eligible fixtures", len(events), flush=True)

    def save(k, part, obj):
        store(f"{root}/{k}/{run}-{attempt}/{part}.json.gz", obj)

    stats = collect(events, keys, day, save)
    if any(s["stop"] not in ("queue_exhausted", "zero_yield_20", "limit", "cutoff")
           for s in stats.values()):
        raise RuntimeError("provider stop, inspect sanitized receipts")


if __name__ == "__main__":
    main()
