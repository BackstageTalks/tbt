"""One shared queue for independently scoped tennis workloads. No network I/O."""
from datetime import datetime
from zoneinfo import ZoneInfo
from tennis_key_config import secret_name, PREFIX

PURPOSES = {
    "main": ("challenger_stats", "atp_history"),
    "B": ("wta125", "wta_history"),
    "BT": ("historical_odds", "surface_elo"),
    "D": ("itf_men", "player_profiles"),
    "K": ("itf_women", "charting_match"),
    "L": ("tournaments_venues", "player_lookup"),
    "M": ("historical_rankings", "performance_reports"),
}
ROUTES = {(provider, purpose): secret_name(provider, slot)
          for slot, pair in PURPOSES.items()
          for provider, purpose in zip(("raptor", "abstract"), pair)}


KEY_DAY = 50
KEY_MONTH = 1000
DAILY_TARGET = HARD_STOP = 350


def schedule_once(pending, snapshots, reserve, send,
                  now=lambda: datetime.now(ZoneInfo("Europe/Bratislava")),
                  *, extra_for=(), approved=None):
    """Up to 50 per account and 350 per provider, including extra work.

    Snapshots map authorized routes to (remaining, reserved_today, reset).
    reserve(route, reset, day, provider_cap) must atomically check the route
    balance and debit the persistent provider/day total across all slots,
    including failed attempts. A monthly reset never resets the daily total.
    Each send makes one attempt. False stops that route.
    """
    extra_for = set(extra_for)
    if set(pending) - ROUTES.keys() or extra_for - PREFIX.keys():
        raise ValueError("unassigned purpose or provider")
    start = now()
    limits = {p: HARD_STOP if p in extra_for else DAILY_TARGET for p in PREFIX}
    totals = dict.fromkeys(PREFIX, 0)
    queues = {}
    for route in ROUTES:
        if route not in snapshots:
            continue
        remaining, used, reset = snapshots[route]
        if any(type(n) is not int or n < 0 for n in (remaining, used)):
            raise ValueError("invalid quota snapshot")
        totals[route[0]] += used
        if route in pending and remaining and reset > start:
            queues[route] = (iter(pending[route]), reset, min(remaining, KEY_DAY))
    attempts = 0
    while queues:
        for route in tuple(queues):
            items, reset, left = queues.pop(route)
            provider = route[0]
            cap = limits[provider] if approved is None else min(KEY_DAY, approved[route])
            if cap <= 0 or totals[provider] >= limits[provider]:
                continue
            try:
                request = next(items)
            except StopIteration:
                continue
            current = now()
            if current.date() != start.date():
                return attempts
            if current >= reset:
                continue
            claim = getattr(request, "claim", None)
            if claim is not None and not claim():
                continue
            if not reserve(route, reset, start.date(), cap):
                continue
            totals[provider] += 1
            attempts += 1
            if send(route, ROUTES[route], request) is not False and left > 1:
                queues[route] = (items, reset, left - 1)
    return attempts


if __name__ == "__main__":
    from collections import Counter
    from datetime import timedelta
    start = datetime(2026, 12, 16, tzinfo=ZoneInfo("Europe/Bratislava"))
    assert len(ROUTES) == 14 and len(set(ROUTES.values())) == 14
    assert {name for (p, _), name in ROUTES.items() if p == "abstract"} == {secret_name("abstract", s) for s in PURPOSES}
    for days in (28, 29, 30, 31):
        reset = start + timedelta(days=days)
        used = Counter()
        seen = Counter()

        def debit(route, cycle, day, cap):
            key = (route[0], day)
            if used[key] >= cap:
                return False
            used[key] += 1
            return True

        def send(route, key, item):
            assert ROUTES[route] == key
            seen[route[0]] += 1

        def simulate(states, extra=()):
            return schedule_once({k: range(1000) for k in ROUTES}, states, debit,
                                 send, lambda: start, extra_for=extra)

        states = {k: (1000, 0, reset) for k in ROUTES}
        assert simulate(states) == 700
        assert seen == {"raptor": 350, "abstract": 350}
        assert simulate(states) == 0
        assert simulate(states, ["raptor"]) == 0
        assert seen == {"raptor": 350, "abstract": 350}
        assert simulate(states, PREFIX) == 0
        assert seen == {"raptor": 350, "abstract": 350}
        assert simulate(states, PREFIX) == 0
        print("OFFLINE days", days, "50 per key, hard stop 350 each, replay 0")
        used.clear()
        route = next(iter(ROUTES))
        assert simulate({route: (0, 0, reset)}) == 0
        assert simulate({route: (1000, 0, start)}) == 0
        assert simulate({}) == 0
        assert simulate({route: (10, 0, reset)}) == 10
        assert simulate({route: (500, 349, reset)}, PREFIX) == 1
