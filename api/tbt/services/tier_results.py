"""Private, read-only view over frozen offer captures and completed CDB rows."""
from collections import defaultdict
from datetime import datetime, timezone
from random import Random
from zoneinfo import ZoneInfo

from .offer_shadow import _num, _ts, _digest, _row_won, SCHEMA
from .tiers import tier_of

LOCAL = ZoneInfo("Europe/Bratislava")
WINDOWS = (14, 30, 90, 180)


def quote_snapshot(picks, clock):
    """Refresh observations are for CLV only, never new stakes."""
    rows = []
    for p in picks:
        at, price = _ts(p.get("captured_at")), _num(p.get("odds"))
        start = _ts(p.get("scheduled_at"))
        if at and start and at <= clock < start and price and price > 1 and p.get("provider_id"):
            rows.append([str(p.get("event_id")), str(p.get("selection_id")), str(p["provider_id"]),
                         p.get("market"), p.get("ou_side"), _num(p.get("market_line")), at.isoformat(), price])
    return rows


def totals(picks, sources):
    for pick in picks:
        event = str(pick.get("event_id"))
        src = sources.get(event)
        market = pick.get("market")
        line = _num(pick.get("market_line"))
        if not src or market not in ("games", "sets", "aces", "double_faults") or line is None:
            continue
        selected = str(pick.get("selection_id"))
        side = pick.get("ou_side")
        players = [str(src[p]["id"]) for p in ("player1", "player2")]
        if market in ("games", "sets"):
            side = (selected.split(":") + [""])[1]
            selected = ""
        elif selected not in players:
            continue
        if side in ("over", "under"):
            yield dict(section=market + "_" + side, event_id=event, market_line=line,
                       selected_player_id=selected, player1_id=players[0], player2_id=players[1],
                       scheduled_at=str(src["scheduled_at"]), match_id=str(src.get("id")),
                       quote_key=[event, str(pick.get("selection_id")), str(pick.get("provider_id")),
                                  market, pick.get("ou_side"), line],
                       odds=_num(pick.get("odds")), quote_at=str(pick.get("captured_at") or ""))


def closing_quotes(snapshots):
    quotes = defaultdict(list)
    for snap in snapshots:
        observed = _ts(snap.get("generated_at"))
        for *key, stamp, price in snap.get("tier_quotes") or []:
            at = _ts(stamp)
            if observed and at and at <= observed and price > 1:
                quotes[tuple(key)].append((at, observed, price))
        for card in snap.get("rows") or []:
            market = card.get("two_way_market") or {}
            at = _ts(market.get("captured_at"))
            if not at or not observed or at > observed:
                continue
            for key in ("player1", "player2"):
                price = _num(market.get(key + "_odds"))
                if price and price > 1:
                    quotes[str(card.get("event_id")), str((card.get(key) or {}).get("id")),
                           str(market.get("provider_id"))].append((at, observed, price))
    return quotes


def observations(history, matches, now):
    from .tiers import UNKNOWN
    snaps = history.get("snapshots", [])
    quotes = closing_quotes(snaps)
    index = {str(m.match_id): m for m in matches if m.is_completed}
    seen, days = set(), set()
    for snap in snaps:
        cap = snap.get("offer_shadow") or {}
        clock = _ts(cap.get("captured_at"))
        day = cap.get("public_offer_day")
        if (not clock or not day or day in days or cap.get("schema") != SCHEMA
                or cap.get("sha256") != _digest(cap)):
            continue
        days.add(day)
        variants = cap["variants"]
        for key in ("tier_baseline", "aces_line_first", "value_all_no_sr", "top_low_odds"):
            if "tier_baseline" in variants and key in ("value_all_no_sr", "top_low_odds"):
                continue
            for row in variants.get(key, []):
                m = index.get(row["match_id"])
                start = _ts(row["scheduled_at"])
                odds = _num(row.get("odds"))
                sel, section = row["selected_player_id"], row["section"]
                players = {row["player1_id"], row["player2_id"]}
                if (not m or not start or not odds or odds <= 1 or len(players) != 2
                        or players != {str(m.player1_id), str(m.player2_id)}
                        or str(m.winner_id) not in players or not _ts(m.scheduled_at)):
                    continue
                start = min(start, _ts(m.scheduled_at))
                at = _ts(row.get("quote_at"))
                if not clock < start < now or (row.get("quote_at") and (not at or at > clock)):
                    continue
                contract = (m.match_id, section, sel, row.get("market_line"))
                if contract in seen:
                    continue
                seen.add(contract)
                tier = row.get("competition_tier") or tier_of(vars(m))
                clv = None
                quote_key = tuple(row.get("quote_key") or ())
                if section in ("top", "value"):
                    if sel not in players:
                        continue
                    won = _row_won(row, m)
                    provider = str(row.get("provider_id") or "")
                    if provider:
                        quote_key = (row["event_id"], sel, provider)
                else:
                    metric, side = section.rsplit("_", 1)
                    stat = "total_" + metric
                    if metric in ("aces", "double_faults"):
                        if sel not in players:
                            continue
                        stat = ("p1_" if sel == str(m.player1_id) else "p2_") + metric
                    count = _num((m.stats or {}).get(stat))
                    line = _num(row.get("market_line"))
                    if line is None or count == line:
                        continue
                    won = None if count is None or count < 0 else (count > line) == (side == "over")
                later = quotes.get(quote_key, ())
                close = max((q for q in later if clock < q[0] <= q[1] < start), default=None)
                if close:
                    clv = odds / close[2] - 1
                yield [int(start.timestamp()), tier or UNKNOWN, section, odds, won, clv, str(m.match_id)]


def metrics(rows, days):
    # Equal stakes. Resample whole betting days to preserve same-day correlation.
    settled = [r for r in rows if r[4] is not None]
    n = len(settled)
    profit = peak = drawdown = 0
    daily = defaultdict(list)
    buckets = {"1.40–1.70": [], "1.70–2.20": [], ">2.20": []}
    clvs = []
    for ts, _, _, odds, won, clv, _ in settled:
        gain = odds - 1 if won else -1
        profit += gain
        peak = max(peak, profit)
        drawdown = max(drawdown, peak - profit)
        daily[datetime.fromtimestamp(ts, LOCAL).date().isoformat()].append(gain)
        if odds >= 1.4:
            buckets["1.40–1.70" if odds < 1.7 else "1.70–2.20" if odds <= 2.2 else ">2.20"].append(gain)
        if clv is not None:
            clvs.append(clv)
    series, running = [], 0
    blocks = []
    for day, gains in daily.items():
        running += sum(gains)
        series.append([day, round(running, 5)])
        blocks.append((sum(gains), len(gains)))
    lower = None
    if len(blocks) >= 2:
        rng = Random(2311)
        samples = []
        for _ in range(1000):
            gains, counts = zip(*rng.choices(blocks, k=len(blocks)))
            samples.append(sum(gains) / sum(counts))
        lower = sorted(samples)[24]
    return dict(n=n, hit_rate=sum(r[4] for r in settled)/n if n else None,
                roi=profit/n if n else None, lower=lower, tips_day=n/days,
                avg_odds=sum(r[3] for r in settled)/n if n else None,
                clv=sum(clvs)/len(clvs) if clvs else None, clv_n=len(clvs),
                drawdown=drawdown, series=series,
                coverage=len({r[6] for r in settled})/len({r[6] for r in rows}) if rows else None,
                buckets={k: dict(n=len(v), roi=sum(v)/len(v) if v else None) for k,v in buckets.items()})


def rolling(months, now=None):
    now = now or datetime.now(timezone.utc)
    today = now.astimezone(LOCAL).date()
    groups = defaultdict(list)
    for month in months.values():
        for row in month.get("tier_rows", []):
            age = (today - datetime.fromtimestamp(row[0], LOCAL).date()).days
            if row[0] < now.timestamp() and 0 <= age < 180:
                groups[row[1], row[2]].append((row, age))
    return [dict(tier=t, market=m, windows={str(d): metrics(
        [r for r, age in sorted(items, key=lambda x: x[0][0]) if age < d], d) for d in WINDOWS})
            for (t, m), items in sorted(groups.items())]
