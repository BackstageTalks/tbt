"""One explicit notice per TT or handball match added during the day.

A TT match offered without a Slovak price is usable only once the price comes, so its first price counts as added.

Runs after a verified board has been stored. A send is claimed durably
before transport, so a republished board or a retry never repeats a notice and
an ambiguous attempt is never replayed. The lock screen shows the match and its
start, never the pick.
"""
from collections import Counter
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import time

from .offer_push import TABLE, HEX_DIGEST, _get, _record_result, _try_create, _utc
from .tt_board import TZ, betting_day, mark_added

PARTITION = "tt"
HANDBALL = "hb"
NOTICE = {PARTITION: ("tt_added", "TT · doplnený zápas", "/#tt"),
          HANDBALL: ("hb_added", "Hádzaná · doplnený zápas", "/#handball")}
MAX_SECONDS = 12
MAX_ATTEMPTS = 100
MIN_LEAD = timedelta(minutes=2)


def due(board, now):
    rows = []
    for r in board.get("items") or []:
        start = datetime.fromisoformat(r["start"])
        if r.get("added") is True and r.get("score") is None and not r.get("excluded") and start > now + MIN_LEAD:
            rows.append(r)
    return sorted(rows, key=lambda r: r["start"])


def with_priced(table, board, now):
    """TOP plus the LOCKS that got their first price after they were offered, or were added with one.

    A marker is stored while a match waits for a price. Without it the price was there from the start.
    The first run of the day only stores its time, so neither the morning offer nor a deployment sends
    anything already shown. A Czech price does not count, members here cannot use it.
    """
    day, news = board.get("day"), []
    if day != betting_day(now).isoformat():
        return board
    part = f"tt-price-{day}"
    _try_create(table, {"PartitionKey": part, "RowKey": "since", "at": now.isoformat()})
    since = datetime.fromisoformat(_get(table, part, "since")["at"])
    for r in mark_added((board.get("winners") or {}).get(day) or []):
        if r.get("score") is not None or r.get("excluded") or datetime.fromisoformat(r["start"]) <= now + MIN_LEAD:
            continue
        key, priced = match_key(day, r), any(b["book"].endswith(" SK") for b in r["books"])
        marker = _get(table, part, key)
        if marker is None:
            if not priced:
                _try_create(table, {"PartitionKey": part, "RowKey": key, "state": "waiting"})
            elif r.get("added") and datetime.fromisoformat(r["observed"]) > since:
                news.append({**r, "card": "winner"})
        elif priced:
            if not marker.get("priced_at"):
                marker = {"PartitionKey": part, "RowKey": key, "state": "priced", "priced_at": now.isoformat()}
                table.update_entity(marker, mode="merge")
            news.append({**r, "card": "winner", "added": True, "priced": True, "observed": marker["priced_at"]})
    return {**board, "items": [*(board.get("items") or []), *news]}


def match_key(day, row):
    # Keep every existing outbox key stable. Setka has no prior public notices.
    parts = [day, row["start"], *row["players"]]
    if row.get("league") == "Setka Cup":
        parts.append(row["league"])
    return sha256("\0".join(parts).encode()).hexdigest()


def payload(day, row, sport=PARTITION):
    kind, title, url = NOTICE[sport]
    if row.get("priced"):
        title = "TT · doplnený kurz"
    local = datetime.fromisoformat(row["start"]).astimezone(TZ)
    return {"type": kind, "title": title,
            "body": f"{local:%H:%M} · {row['players'][0]} – {row['players'][1]}",
            "url": url, "tag": f"blinq-{sport}-" + match_key(day, row)[:24]}


def drain(table, board, *, now, recipients, recheck, send, clock=None, sport=PARTITION, sees=None):
    """sees(device, row) keeps a notice from naming a match that is locked for the member."""
    clock = clock or (lambda: datetime.now(timezone.utc))
    day, rows = board.get("day"), due(board, now)
    if day != betting_day(now).isoformat() or not rows:
        return {"attempts": 0}
    counts, deadline = Counter(attempts=0, accepted=0, ambiguous=0), time.monotonic() + MAX_SECONDS
    access = {}
    for device in list(recipients()):
        endpoint, consented = device.get("RowKey"), _utc(device.get("updated_at"))
        if (device.get("PartitionKey") != sport or not isinstance(endpoint, str)
                or not HEX_DIGEST.fullmatch(endpoint) or not consented):
            continue
        for row in rows:
            if counts["attempts"] >= MAX_ATTEMPTS or time.monotonic() >= deadline:
                return dict(counts)
            remaining = int((datetime.fromisoformat(row["start"]) - clock()).total_seconds())
            # Only matches added after this device opted in.
            if consented > datetime.fromisoformat(row["observed"]) or remaining <= 60:
                continue
            claim = {"PartitionKey": f"{sport}-{day}",
                     "RowKey": sha256((match_key(day, row) + endpoint).encode()).hexdigest(),
                     "state": "dispatching", "claimed_at": clock().isoformat()}
            if _get(table, claim["PartitionKey"], claim["RowKey"]) is not None:
                continue
            if endpoint not in access:
                access[endpoint] = recheck(device)
            if not access[endpoint]:
                break
            if sees is not None and not sees(device, row):
                continue
            if not _try_create(table, claim):
                continue
            counts["attempts"] += 1
            try:
                send(access[endpoint], payload(day, row, sport), min(3600, remaining))
            except Exception as exc:
                counts["ambiguous"] += 1
                _record_result(table, claim, "ambiguous")
                if getattr(getattr(exc, "response", None), "status_code", None) in (404, 410):
                    access[endpoint] = None
                    break
            else:
                counts["accepted"] += 1
                _record_result(table, claim, "accepted")
    return dict(counts)
