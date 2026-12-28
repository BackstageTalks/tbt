"""Aggregate-only offline B2 replay of the approved frozen operational days."""
from collections import defaultdict
from datetime import timedelta
import json
import os
import math

from replay_winner_waves import parse, inputs, pages, mornings, outcomes, grade, interval
from winner_price_waves import prepare, decorate, event_id, price_row, context
from tbt.services.winner_wave import choose, two_wave, model_for
from tbt.services.market_selection import select_market_sections
from tbt.services.top_blend import ENV, late_context


def metric(rows, observed):
    totals = [0, 0, 0., 0., 0.]
    for card, at in rows:
        graded = grade(observed, card, at)
        if graded not in (0, 1):
            continue
        p = min(1-1e-12, max(1e-12, float(card.get("blend_probability", card["probability"]))))
        odds = float(card["odds"])
        totals[0] += 1
        totals[1] += graded
        totals[2] += odds
        totals[3] += -math.log(p if graded else 1-p)
        totals[4] += graded*odds-1
    return totals


def report(arms, observed):
    out = {}
    daily = {}
    n = len(next(iter(arms.values())))
    for arm, days in arms.items():
        stats = {day: metric(rows, observed) for day, rows in days.items()}
        count, wins, odds, ll, units = (sum(x[i] for x in stats.values()) for i in range(5))
        issued = sum(map(len, days.values()))
        daily[arm] = stats
        out[arm] = {"picks": issued, "picks_per_day": issued/n, "zero_days": sum(not x for x in days.values()),
                    "settled": count, "hit_rate": wins/count if count else None,
                    "mean_odds": odds/count if count else None,
                    "log_loss": ll/count if count else None, "unit_roi": units/count if count else None}
    before, after = daily["before"], daily["after"]
    result = out["before"], out["after"]
    ci = {}
    for index, label in ((1,"hit_rate"),(3,"log_loss"),(4,"unit_roi")):
        ci[label] = interval({day: (after[day][index], after[day][0], before[day][index], before[day][0])
                              for day in before})
    first, second = result
    out["delta_after_minus_before_ci95"] = ci
    out["status"] = ("PASS" if first["log_loss"] is not None and second["log_loss"] is not None
                     and second["log_loss"] <= first["log_loss"]
                     and second["zero_days"] <= first["zero_days"] else "NOT_PASSED")
    return out


def replay(days, observed):
    arms = defaultdict(dict)
    for day in days:
        os.environ[ENV] = "false"
        baseline = select_market_sections(day.rows, public_offer_day=day.key)
        arms["before"][day.key] = [(x, day.observed) for x in baseline["top_daily_picks"]]
        eligible = [(t, ev) for t, ev in day.pages if timedelta(0) <= day.observed-t <= timedelta(hours=8)]
        quotes, links = prepare(day.rows, eligible[-1][1] if eligible else [], {}, now=day.observed, day=day.key)
        os.environ[ENV] = "true"
        first = select_market_sections(day.rows, winner_quotes=quotes, public_offer_day=day.key)
        arms["after"][day.key] = [(x, day.observed) for x in first["top_daily_picks"]]
        # Only an explicitly unpriced original match can join later; never
        # reinterpret a formerly priced but unverifiable historical bookmaker.
        prior = {"upcoming": [r for r in day.rows if not r.get("priced") and event_id(r) not in quotes]}
        decorate(prior, {}, {}, now=day.observed)
        ledger = []
        for section,key in (("top_daily","top_daily_picks"),("prime","prime_picks"),("value","value_picks")):
            for card in first[key]:
                ledger.append({"event_id":event_id(card),"market_publications":[{
                    "market":"match_winner","section":section,"betting_day":day.key,
                    "publication_status":"published","issued_at":day.observed.isoformat(),"added":False
                }]})
        additions = []
        for stamp in day.refresh:
            board = [(t, ev) for t,ev in day.pages if timedelta(0)<=stamp-t<=timedelta(hours=8)]
            if not board: continue
            late = late_context(prior, ledger, day.key, morning=False)
            if not late["remaining"]: break
            late_quotes, _ = prepare([r for r in day.rows if event_id(r) in late["prior"]],
                                      board[-1][1], {}, now=stamp, day=day.key)
            on = select_market_sections(day.rows, winner_quotes=late_quotes, top_late_context=late,
                                        public_offer_day=day.key)
            for card in on["top_daily_picks"]:
                # Preserve the existing intraday 30-minute publication cutoff.
                from tbt.services.winner_wave import start_time
                if stamp + timedelta(minutes=30) >= start_time(card): continue
                additions.append((card,stamp))
                ledger.append({"event_id":event_id(card),"market_publications":[{
                    "market":"match_winner","section":"top_daily","betting_day":day.key,
                    "publication_status":"published","issued_at":stamp.isoformat(),"added":True
                }]})
        arms["added"][day.key] = additions
    return report(arms, observed)


def main():
    args = parse()
    paths, ledger = inputs(args.predictions)
    observed = outcomes(ledger)
    os.environ["TBT_MARKET_BLEND"] = "true"
    days = mornings(paths, pages(args.pages,args.provenance))
    print(json.dumps({"days":len(days), **replay(days, observed)},sort_keys=True,allow_nan=False))


if __name__ == "__main__":
    main()
