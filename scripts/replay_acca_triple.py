"""Private aggregate-only replay, approved frozen operational days only."""
import json
from datetime import timedelta
from math import prod
from collections import Counter

from replay_winner_waves import parse, inputs, pages, mornings, outcomes, grade, interval, page_groups
from winner_price_waves import price_row, pulse_pairs
from tbt.services.acca_triple import eligible_legs, choose_ticket, only_common_book_block

def replay(days, observed, size):
    counts=Counter()
    daily={}
    for day in days:
        groups=page_groups(day)
        ticket=None
        issue=None
        blocked=False
        for stamp in [day.observed,*day.refresh]:
            latest=[(t,ev) for t,ev in day.pages if timedelta(0)<=stamp-t<=timedelta(hours=8)]
            links=pulse_pairs(latest[-1][1],day.rows,stamp) if latest else {}
            catalog=eligible_legs(day.rows,links,day=day.key,now=stamp,price_row=price_row)
            candidate=choose_ticket(catalog,day=day.key,now=stamp,added=stamp>day.observed,size=size)
            if candidate:
                ticket=candidate;issue=stamp;break
            blocked=blocked or only_common_book_block(catalog,size)
        daily[day.key]=(0.,0.,0.,0.)
        if not ticket:
            counts["no_common_book_days"]+=int(blocked)
            continue
        counts["ticket_days"]+=1
        counts["added"]+=int(ticket["added"])
        prices=[leg["odds"] for leg in ticket["legs"]]
        day_rows={str(r["event_id"]):r for r in day.rows}
        results=[grade(observed,day_rows[leg["event_id"]],issue) for leg in ticket["legs"]]
        counts["graded_legs"]+=sum(x in (0,1) for x in results)
        counts["won_legs"]+=sum(x==1 for x in results)
        if 0 in results:
            units=-1.;won=0
        elif any(x is None for x in results):
            counts["pending"]+=1;continue
        elif all(x=="void" for x in results):
            counts["void"]+=1;continue
        else:
            units=prod(odd for odd,y in zip(prices,results) if y==1)-1;won=1
        counts["settled"]+=1;counts["won"]+=won
        counts["odds_sum"]+=ticket["odds"]
        counts["probability_sum"]+=ticket["probability"]
        daily[day.key]=(units,1,0.,1)
    settled=counts["settled"]
    return {**dict(counts),"days":len(days),"hit_rate":counts["won"]/settled if settled else None,
            "average_price":counts["odds_sum"]/settled if settled else None,
            "mean_claimed_chance":counts["probability_sum"]/settled if settled else None,
            "leg_hit_rate":counts["won_legs"]/counts["graded_legs"] if counts["graded_legs"] else None,
            "roi":sum(x[0] for x in daily.values())/settled if settled else None,
            "roi_ci95":interval(daily),"status":"NOT_PROVEN"}

def main():
    args=parse();paths,ledger=inputs(args.predictions)
    days=mornings(paths,pages(args.pages,args.provenance));observed=outcomes(ledger)
    print(json.dumps({"triple":replay(days,observed,3),"private_double":replay(days,observed,2)},
                     sort_keys=True,allow_nan=False))

if __name__=="__main__":main()
