"""Bounded read-only PulseScore probe: do Slovak bookmakers price tennis aces?

At most MAX_CALLS requests. The public log holds counts only; quotes go to private tbt-data.
"""
import base64
from collections import Counter
from datetime import datetime, timezone
import gzip
import json
import os
import re
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

BOOKS = ("nike-sk", "tipsport", "fortuna-sk", "doxxbet-sk")
MAX_CALLS, PER_BOOK = 40, 10
DATA = "https://api.github.com/repos/BackstageTalks/tbt-data"
WANTED = re.compile(r"\b(aces?|es|es[aá]|double[ _]faults?|dvojchyb\w*)\b", re.I)


def special(market):
    key = str(market.get("canonicalMarket") or "")
    return "ACES" in key or "DOUBLE_FAULTS" in key or bool(WANTED.search(str(market.get("rawName") or "")))


def fetch(book, page):
    request = Request(f"https://api.pulsescore.net/api/{book}/tennis/events?limit=30&page={page}",
                      headers={"X-Secret": os.environ["PULSE"], "Accept-Encoding": "gzip",
                               "User-Agent": "BlinQ/1.0", "Accept": "application/json"})
    with urlopen(request, timeout=40) as response:
        raw = response.read()
        if response.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
        return json.loads(raw), response.headers.get("X-RateLimit-Remaining")


def events_of(payload):
    for key in ("events", "data", "items", "results"):
        if isinstance(payload.get(key), list):
            return payload[key]
    return next((v for v in payload.values() if isinstance(v, list)), [])


def summarize(events):
    markets, with_special, leagues = Counter(), 0, Counter()
    for event in events:
        found = [m for m in event.get("markets") or [] if special(m)]
        for market in found:
            markets[str(market.get("canonicalMarket"))] += 1
        with_special += bool(found)
        if found:
            leagues[str(event.get("league"))] += 1
    return dict(events=len(events), with_markets=sum(bool(e.get("markets")) for e in events),
                with_aces_or_df=with_special, markets=dict(markets), leagues=len(leagues))


def archive(document):
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    body = {"branch": "main", "message": "Archive PulseScore SK probe [skip ci]",
            "content": base64.b64encode(gzip.compress(json.dumps(document).encode())).decode()}
    headers = {"Authorization": "Bearer " + os.environ["TBT_DATA_GH_TOKEN"], "Accept": "application/vnd.github+json"}
    with urlopen(Request(DATA, headers=headers), timeout=30) as response:
        if json.load(response).get("private") is not True:
            raise SystemExit("archive is not private")
    with urlopen(Request(f"{DATA}/contents/research/pulse-probe/{stamp}.json.gz", method="PUT",
                         data=json.dumps(body).encode(), headers=headers), timeout=60):
        pass


def main():
    if not os.environ.get("PULSE", "").strip():
        raise SystemExit("PULSE secret is missing")
    calls, private = 0, {}
    for book in BOOKS:
        events, status, left = [], "ok", None
        for page in range(1, PER_BOOK + 1):
            if calls >= MAX_CALLS:
                status = "call_cap"
                break
            calls += 1
            try:
                payload, left = fetch(book, page)
            except HTTPError as error:
                status = f"HTTP_{error.code}"
                break
            except (URLError, OSError, ValueError) as error:
                status = type(error).__name__
                break
            events += events_of(payload)
            if page == 1:
                print(book, "envelope", sorted(payload)[:12], "total", payload.get("total"))
            time.sleep(1.3)
            if not payload.get("hasNextPage"):
                break
        private[book] = events
        print(json.dumps({"bookmaker": book, "status": status, "remaining": left, **summarize(events)}, ensure_ascii=False))
    print("calls", calls)
    archive({"at": datetime.now(timezone.utc).isoformat(), "books": private})


if __name__ == "__main__":
    main()
