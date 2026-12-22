"""Read-only planning for ATP Challenger and WTA 125 listing credits."""
import datetime as dt

ROUND = {
    "round of 32": "r32", "round of 16": "r16", "quarterfinals": "qf",
    "semifinals": "sf", "final": "final", "qualification round 1": "q1",
    "qualification round 2": "q2", "qualification final": "q_final",
}


def round_code(value):
    name = str(value or "").strip().lower()
    return ROUND.get(name, name)


def pairable(row, normalize):
    # Necessary conditions for the existing full-name, winner and games join.
    a, b = row["p"]
    if (a[0] == b[0] or row["winner"] not in (a[0], b[0])
            or any(pid in ("", "None", "nan", None) for pid in (a[0], b[0]))):
        return False
    names = [normalize(a[1]), normalize(b[1])]
    return bool(all(names) and names[0] != names[1] and all(
        row["st"].get(f"p{i}_games_won") is not None for i in (1, 2)))


def windows(periods, targets, gaps):
    """Prefer complete set evidence, then distinct cards and missing fields."""
    ranked = []
    for first, last in periods:
        start, end = first - dt.timedelta(days=3), last + dt.timedelta(days=16)
        cards = {r["id"]: r for r in targets if start <= r["day"] <= end}
        if not cards:
            continue
        complete = 0
        for row in cards.values():
            st = row["st"]
            sets = st.get("total_sets")
            if sets in (2, 3) and all(st.get(f"p{i}_set{n}_games") is not None
                                      for n in range(1, int(sets)+1) for i in (1, 2)):
                complete += 1
        ranked.append((complete, len(cards), sum(len(gaps(r)) for r in cards.values()), first, last))
    return [(first, last) for *_, first, last in sorted(ranked, reverse=True)]


def consistent_listing(item, row, side, tour, level):
    """Reject contrary evidence before buying a detail. This is not a write gate."""
    event = item.get("tournament") or {}
    rnd = round_code(row.get("round_name"))
    # Some two-round qualifying draws call Q1 a semifinal. Only the
    # importer can resolve this from independent peer matches.
    stage = round_code(item.get("round"))
    tentative = (stage, rnd) == ("q_sf", "q1")
    if (not isinstance(event, dict) or event.get("level", level) != level
            or event.get("circuit", tour) != tour
            or item.get("score_status", "completed") != "completed"
            or (rnd and stage != rnd and not tentative)):
        return False
    import re
    pairs = str(item.get("score") or "").replace(",", " ").split()
    st = row["st"]
    if len(pairs) not in (2, 3) or st.get("total_sets") not in (None, len(pairs)):
        return False
    for n, token in enumerate(pairs, 1):
        if not re.fullmatch(r"(?:6-[0-4]|[0-4]-6|7-5|5-7|(?:7-6|6-7)(?:\(\d+\))?)", token):
            return False
        for player, pos in ((side, 0), (3-side, 2)):
            if st.get(f"p{player}_set{n}_games") not in (None, int(token[pos])):
                return False
    return sum(t[0] > t[2] for t in pairs) == 2 and pairs[-1][0] > pairs[-1][2]
