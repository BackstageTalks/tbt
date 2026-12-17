"""Generate one request at a time for the shared scheduler."""
from collections import deque


def history(player, tour, get_page, accept, more_needed):
    if tour not in ("atp", "wta") or not player:
        raise ValueError("invalid player selection")
    offset = 0
    seen = set()
    while more_needed():
        params = dict(player=player, tour=tour, limit=500, raw=0, offset=offset)
        if tour == "wta":
            params["career"] = "true"
        def request(key, params=params):
            page = get_page(key, "matches", params)
            rows = page["matches"]
            if not isinstance(rows, list) or not rows or len(rows) > 500:
                return False
            fresh = [r for r in rows if r.get("match_id") and r["match_id"] not in seen]
            if not fresh:
                return False
            for row in fresh:
                if row["match_id"] not in seen:
                    accept(row)
                    seen.add(row["match_id"])
            cursor.append(page.get("next_offset"))
            return True
        cursor = deque()
        yield request
        nxt = cursor.popleft() if cursor else None
        if type(nxt) is not int or nxt <= offset:
            return
        offset = nxt


def raptor(filters, get_page, paired_gap, accept, more_needed):
    cursor = None
    visited = set()
    seen = set()
    while more_needed():
        params = dict(filters, limit=100)
        if cursor is not None:
            params["cursor"] = cursor
        pages = deque()
        def listing(key, params=params):
            page = get_page(key, "/matches", params)
            if not isinstance(page["data"], list) or not 0 < len(page["data"]) <= 100:
                return False
            pages.append(page)
            return True
        yield listing
        if not pages:
            return
        page = pages.popleft()
        before = len(seen)
        for row in page["data"]:
            mid = row.get("id")
            if type(mid) is not int or mid <= 0 or mid in seen:
                continue
            seen.add(mid)
            if not more_needed():
                return
            if row.get("has_stats") is not True or not paired_gap(row):
                continue
            if row.get("stats"):
                accept(row, row["stats"])
                continue
            def detail(key, mid=mid, row=row):
                stats = get_page(key, f"/matches/{mid}/stats", {})["data"]
                if not isinstance(stats, dict) or stats.get("match_id") != mid:
                    return False
                accept(row, stats)
                return True
            yield detail
        cursor = (page.get("meta") or {}).get("next_cursor")
        if len(seen) == before or not cursor or cursor in visited:
            return
        visited.add(cursor)
